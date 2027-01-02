from __future__ import annotations

import json
from datetime import datetime
from itertools import islice
from typing import Any, Callable

from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.extensions.runtime.execution_log import ExecutionLog
from app.models.sync_execution import SyncExecution
from app.models.sync_execution_file import SyncExecutionFile

from .lifecycle import _now_ts, retry_sync_write

_MAX_EVENTS = 500


def store_file_rows(db: Session, execution: SyncExecution, file_rows: dict[str, dict[str, Any]]) -> None:
    if file_rows and execution.id:
        now = datetime.now()
        db.execute(delete(SyncExecutionFile).where(SyncExecutionFile.sync_execution_id == int(execution.id)))
        db.add_all(
            [
                SyncExecutionFile(
                    sync_execution_id=int(execution.id),
                    path=str(p),
                    action=str(v.get("action") or "copy"),
                    status=str(v.get("status") or "pending"),
                    size=v.get("size"),
                    message=v.get("message"),
                    created_at=now,
                    updated_at=now,
                )
                for p, v in file_rows.items()
            ]
        )
        db.commit()


class SyncProgress:
    def __init__(
        self,
        execution_id: int,
        log: ExecutionLog,
        stats: dict[str, Any],
        *,
        flush_terminal: bool,
        on_copy_success: Callable[[str], None] | None,
    ):
        self.execution_id = execution_id
        self.log = log
        self.stats = stats
        self._flush_terminal = flush_terminal
        self._on_copy_success = on_copy_success
        self._last_persist = 0.0
        self._pending: dict[str, dict[str, Any]] = {}
        self._finished: set[str] = set()

    def persist(self, force: bool = False) -> None:
        now_ts = _now_ts()
        if not force and now_ts - self._last_persist < 0.8:
            return
        self._last_persist = now_ts
        updates = list(islice(self._pending.items(), 200))

        def write_progress():
            w.execute(
                update(SyncExecution)
                .where(SyncExecution.id == self.execution_id)
                .values(
                    stage=self.log.stage,
                    heartbeat_at=datetime.now(),
                    stats_json=json.dumps(self.stats, ensure_ascii=False),
                    run_log=self.log.render(),
                )
            )
            for p, payload in updates:
                w.execute(
                    update(SyncExecutionFile)
                    .where(SyncExecutionFile.sync_execution_id == self.execution_id, SyncExecutionFile.path == str(p))
                    .values(**payload)
                )
            w.commit()

        with SessionLocal() as w:
            retry_sync_write(w, write_progress)
        for path, payload in updates:
            if self._pending.get(path) is payload:
                del self._pending[path]

    def update_file_row(self, path: str, *, action: str, status: str, size: int | None = None, message: str | None = None) -> None:
        if not path:
            return
        payload: dict[str, Any] = {"action": str(action), "status": str(status), "updated_at": datetime.now()}
        if size is not None:
            payload["size"] = int(size)
        if message is not None:
            payload["message"] = str(message)
        self._pending[str(path)] = payload

    def drain(self) -> None:
        while self._pending:
            self.persist(True)

    def emit_progress(self, event: dict[str, Any] | None = None) -> None:
        stats = self.stats
        payload: dict[str, Any] = {
            "total_files": int(stats.get("total_files") or 0),
            "done_files": int(stats.get("done_files") or 0),
            "copied_files": int(stats.get("copied_files") or 0),
            "deleted_files": int(stats.get("deleted_files") or 0),
            "skipped_files": int(stats.get("skipped_files") or 0),
            "failed_files": int(stats.get("failed_files") or 0),
        }
        if event is not None:
            payload["event"] = event
            if self._on_copy_success and event['action'] == 'copy' and event['status'] == 'success':
                self._on_copy_success(event['path'])
            if self._flush_terminal and event['status'] in ('success', 'skipped', 'failed'):
                self.persist(True)
        self.log.progress(payload)

    def push_event(
        self, action: str, status: str, path: str, *, size: int | None = None, message: str | None = None,
    ) -> dict[str, Any]:
        stats = self.stats
        evt: dict[str, Any] = {
            "ts": datetime.now().isoformat(),
            "action": str(action),
            "status": str(status),
            "path": str(path),
        }
        if size is not None:
            evt["size"] = int(size)
        if message:
            evt["message"] = str(message)

        if self.execution_id and path:
            self.update_file_row(path, action=str(action), status=str(status), size=size, message=(str(message) if message else None))

        terminal = status in {"success", "skipped", "failed"}
        if terminal and path and path not in self._finished:
            self._finished.add(path)
            stats["done_files"] = int(stats.get("done_files") or 0) + 1
            if status == "success":
                if action == "copy":
                    stats["copied_files"] = int(stats.get("copied_files") or 0) + 1
                elif action == "delete":
                    stats["deleted_files"] = int(stats.get("deleted_files") or 0) + 1
            elif status == "skipped":
                stats["skipped_files"] = int(stats.get("skipped_files") or 0) + 1
            else:
                stats["failed_files"] = int(stats.get("failed_files") or 0) + 1

        recent = stats.get("recent_events")
        if not isinstance(recent, list):
            recent = []
            stats["recent_events"] = recent
        recent.append(evt)
        if len(recent) > _MAX_EVENTS:
            del recent[: len(recent) - _MAX_EVENTS]

        if terminal:
            if status == "success":
                self.log.line(f"[ok] {action} {path}")
            elif status == "skipped":
                self.log.line(f"[skip] {action} {path}")
            else:
                self.log.line(f"[fail] {action} {path}{(': ' + message) if message else ''}")

        self.emit_progress(evt)
        self.persist(False)
        return evt
