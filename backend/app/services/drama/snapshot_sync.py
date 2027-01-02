"""On-demand snapshot refreshes. The caller owns the transaction."""
from __future__ import annotations

from collections.abc import Sequence
from enum import Enum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.extensions.runtime.account_manager import DatabaseAccountManager
from app.models.task import Task
from app.schemas.task import SavepathSnapshotSyncItemOut, SavepathSnapshotSyncOut
from app.services.drama import snapshots


class SnapshotStatus(Enum):
    SYNCED = None
    NOT_FOUND = "任务不存在或非追剧任务"
    NO_ACCOUNT = "没有可用的驱动账号"
    SKIPPED = "快照生成失败"


def _account_payload(task: Task) -> dict:
    return {"shareurl": str(task.shareurl or ""), "account_name": getattr(task, "account_name", None)}


def _prepare_accounts(db: Session, tasks: Sequence[Task]) -> DatabaseAccountManager:
    manager = DatabaseAccountManager(db)
    manager.init_for_tasks([_account_payload(task) for task in tasks])
    return manager


def _refresh(db: Session, task: Task, manager: DatabaseAccountManager) -> SnapshotStatus:
    adapter = manager.get_adapter_for_task(_account_payload(task))
    if adapter is None:
        return SnapshotStatus.NO_ACCOUNT
    if not getattr(adapter, "is_active", False):
        adapter.init()
    account_name = str(getattr(adapter, "account_name", "") or getattr(task, "account_name", "") or "").strip()
    row = snapshots.capture_and_upsert_snapshot(
        db,
        task_uid=str(getattr(task, "task_uid", "") or "").strip(),
        savepath=str(getattr(task, "savepath", "") or "").strip(),
        adapter=adapter,
        account_name=account_name,
        emit_line=None,
    )
    return SnapshotStatus.SKIPPED if row is None else SnapshotStatus.SYNCED


def sync_task_snapshot(db: Session, task_id: int) -> SnapshotStatus:
    task = db.get(Task, task_id)
    if task is None or str(getattr(task, "task_type", "") or "") != "drama":
        return SnapshotStatus.NOT_FOUND
    return _refresh(db, task, _prepare_accounts(db, [task]))


def sync_drama_snapshots(db: Session) -> SavepathSnapshotSyncOut:
    query = select(Task).where(Task.task_type == "drama").order_by(Task.id.desc())
    tasks = db.execute(query).scalars().all()
    report = SavepathSnapshotSyncOut(checked=len(tasks), synced=0, skipped=0, failed=0, items=[])
    if not tasks:
        return report

    manager = _prepare_accounts(db, tasks)
    for task in tasks:
        try:
            status = _refresh(db, task, manager)
            message = status.value
            if status is SnapshotStatus.SYNCED:
                report.synced += 1
            elif status is SnapshotStatus.SKIPPED:
                report.skipped += 1
            else:
                report.failed += 1
        except Exception as exc:
            message = str(exc) or type(exc).__name__
            report.failed += 1

        if len(report.items) < 50:
            report.items.append(SavepathSnapshotSyncItemOut(
                task_id=int(getattr(task, "id", 0) or 0),
                task_uid=str(getattr(task, "task_uid", "") or ""),
                taskname=str(getattr(task, "taskname", "") or ""),
                ok=message is None,
                message=message,
            ))
    return report
