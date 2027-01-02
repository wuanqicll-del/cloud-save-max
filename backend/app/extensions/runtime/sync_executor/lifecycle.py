from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.errors import ApiError, bad_request
from app.db.session import SessionLocal, is_sqlite_locked_error
from app.extensions.runtime.execution_log import ExecutionLog
from app.models.sync_execution import SyncExecution
from app.models.sync_execution_file import SyncExecutionFile
from app.models.sync_task import SyncTask
from app.models.sync_task_lock import SyncTaskLock

logger = logging.getLogger(__package__)


def retry_sync_write(db: Session, write: Callable[[], None]) -> None:
    """Replay only a self-contained database write, never a transfer or a notification."""
    for attempt in range(3):
        try:
            write()
            return
        except OperationalError as exc:
            db.rollback()
            if attempt == 2 or not is_sqlite_locked_error(exc):
                raise
            time.sleep(0.2 * (attempt + 1))


class SyncCancelled(Exception):
    def __init__(self, message: str = "cancelled"):
        super().__init__(message)
        self.message = message


class _CancelChecker:
    def __init__(self, sync_execution_id: int):
        self.sync_execution_id = int(sync_execution_id)
        self._cancelled = False
        self._message: str | None = None
        self._last_check_ts = 0.0

    @property
    def message(self) -> str | None:
        return self._message

    def is_cancelled(self, *, force: bool = False) -> bool:
        if self._cancelled:
            return True
        now_ts = _now_ts()
        if not force and now_ts - self._last_check_ts < 0.8:
            return False
        self._last_check_ts = now_ts
        with SessionLocal() as rdb:
            row = (
                rdb.execute(
                    select(SyncExecution.cancel_requested_at, SyncExecution.cancel_message).where(SyncExecution.id == self.sync_execution_id)
                )
                .first()
            )
        if not row:
            return False
        cancel_requested_at, cancel_message = row
        if cancel_requested_at is None:
            return False
        self._cancelled = True
        self._message = str(cancel_message).strip() if cancel_message else None
        return True

    def raise_if_cancelled(self, *, force: bool = False) -> None:
        if self.is_cancelled(force=force):
            raise SyncCancelled(self._message or "cancelled")


def _now_ts() -> float:
    return time.time()


def initial_stats(total: int = 0, skipped: int = 0, recovered: int = 0) -> dict[str, Any]:
    return {
        "total_files": total,
        "done_files": skipped,
        "copied_files": 0,
        "deleted_files": recovered,
        "skipped_files": skipped,
        "failed_files": 0,
        "recent_events": [],
    }


@dataclass
class SyncRun:
    db: Session
    task_id: int
    execution: SyncExecution
    execution_id: int
    _unlock: Any
    _released: bool = False

    @classmethod
    def start(cls, db: Session, task: SyncTask, log: ExecutionLog) -> SyncRun:
        task_id = int(getattr(task, "id", 0) or 0)
        lock_owner = f"{os.getpid()}:{threading.get_ident()}"
        try:
            lock_now = datetime.now()
            db.add(SyncTaskLock(sync_task_id=task_id, locked_at=lock_now, owner=lock_owner))
            db.flush()
            if db.scalar(select(SyncTask.uid).where(SyncTask.id == task_id)) != task.uid:
                db.rollback()
                raise bad_request('SYNC_TASK_CHANGED', '同步任务已删除或变化，请刷新后重试')
        except IntegrityError:
            db.rollback()
            raise ApiError(code="SYNC_TASK_RUNNING", message="同步任务正在执行", http_status=409, detail=str(task_id))

        now = datetime.now()
        execution = SyncExecution(
            sync_task_id=task_id,
            status="running",
            stage=log.stage,
            started_at=now,
            created_at=now,
            heartbeat_at=now,
        )
        execution.stats_json = json.dumps(initial_stats(), ensure_ascii=False)
        try:
            db.add(execution)
            db.flush()
            execution_id = int(execution.id)
            db.commit()
        except Exception:
            db.rollback()
            raise

        unlock = delete(SyncTaskLock).where(
            SyncTaskLock.sync_task_id == task_id, SyncTaskLock.owner == lock_owner,
            SyncTaskLock.locked_at == lock_now,
        )
        return cls(db, task_id, execution, execution_id, unlock)

    def _commit_result(self) -> None:
        self.db.execute(self._unlock)
        self.db.commit()
        self._released = True

    def finish(self, log: ExecutionLog, stats: dict[str, Any], failed_files: int, cleanup_errors: dict[str, str]) -> None:
        execution = self.execution
        execution.status = "failed" if failed_files else "success"
        execution.finished_at = datetime.now()
        execution.stage = log.stage
        execution.stats_json = json.dumps(stats, ensure_ascii=False)
        execution.run_log = log.render()
        execution.message = f"{failed_files} 个文件同步失败" if failed_files else "success"
        if cleanup_errors:
            execution.message += f"，其中 {len(cleanup_errors)} 个源文件清理未完成：{next(iter(cleanup_errors.values()))}"
        execution.heartbeat_at = datetime.now()
        self._commit_result()

    def interrupt(self, log: ExecutionLog, exc: Exception) -> bool:
        execution = self.execution
        self.db.rollback()
        stopped = isinstance(exc, SyncCancelled)
        message = getattr(exc, "message", None) or str(exc).strip() or type(exc).__name__
        log.set_stage("aborted" if stopped else "error")
        log.section("已停止" if stopped else "异常")
        log.line(message)

        def save_interruption():
            if stopped:
                self.db.execute(update(SyncExecutionFile).where(
                    SyncExecutionFile.sync_execution_id == self.execution_id,
                    SyncExecutionFile.status.in_(["pending", "syncing"]),
                ).values(status="aborted", message="aborted", updated_at=datetime.now()))
            execution.status = "aborted" if stopped else "failed"
            execution.finished_at = execution.heartbeat_at = datetime.now()
            execution.stage = log.stage
            execution.run_log = log.render()
            execution.message = f"aborted: {message}" if stopped else message
            self._commit_result()

        retry_sync_write(self.db, save_interruption)
        return stopped

    def release_if_needed(self) -> None:
        if self._released:
            return
        self.db.rollback()

        def release_interrupted():
            # A failed terminal write must not leave a running row blocking resume.
            self.db.execute(update(SyncExecution).where(
                SyncExecution.id == self.execution_id, SyncExecution.status == 'running',
            ).values(status='failed', stage='error', heartbeat_at=datetime.now(), finished_at=datetime.now(),
                     message='同步结果写入失败，下次执行时核对并续接'))
            self._commit_result()

        try:
            retry_sync_write(self.db, release_interrupted)
        except Exception:
            logger.exception('无法保存同步中断状态并释放执行锁 sync_task_id=%s', self.task_id)
