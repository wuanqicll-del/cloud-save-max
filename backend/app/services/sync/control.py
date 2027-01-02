from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session, lazyload

from app.core.errors import ApiError
from app.models.sync_execution import SyncExecution


def require_not_running(db: Session, sync_task_id: int) -> None:
    running_id = db.scalar(
        select(SyncExecution.id)
        .where(SyncExecution.sync_task_id == sync_task_id, SyncExecution.status == "running", SyncExecution.finished_at.is_(None))
        .order_by(SyncExecution.started_at.desc())
        .limit(1)
    )
    if running_id is not None:
        raise ApiError(code="SYNC_TASK_RUNNING", message="同步任务正在执行", http_status=409, detail=str(running_id))


def _require_running(execution: SyncExecution | None) -> SyncExecution:
    if execution is None:
        raise ApiError(code="SYNC_EXECUTION_NOT_FOUND", message="同步执行不存在", http_status=404)
    if execution.status != "running" or execution.finished_at is not None:
        raise ApiError(code="SYNC_EXECUTION_NOT_RUNNING", message="同步执行不在运行中", http_status=409)
    return execution


def request_sync_cancel(
    db: Session,
    sync_task_id: int,
    *,
    execution_id: int,
    actor_user_id: int | None = None,
    cancel_message: str | None = None,
    status_message: str = "cancel requested",
) -> tuple[SyncExecution, bool]:
    """Request cancellation once; the caller owns the audit and commit."""
    running = (SyncExecution.status == "running", SyncExecution.finished_at.is_(None))
    target = (
        select(SyncExecution)
        .options(lazyload("*"))
        .where(SyncExecution.sync_task_id == sync_task_id, SyncExecution.id == execution_id)
        .execution_options(populate_existing=True)
    )
    execution = _require_running(db.scalar(target))
    if execution.cancel_requested_at is not None:
        return execution, False

    now = datetime.now()
    statement = (
        update(SyncExecution)
        .where(
            SyncExecution.id == execution.id,
            SyncExecution.sync_task_id == sync_task_id,
            *running,
            SyncExecution.cancel_requested_at.is_(None),
        )
        .values(cancel_requested_at=now, heartbeat_at=now, stage="aborting", message=status_message)
    )
    if actor_user_id is not None:
        statement = statement.values(cancel_requested_by=actor_user_id, cancel_message=cancel_message)
    if db.execute(statement.execution_options(synchronize_session="fetch")).rowcount == 1:
        return execution, True

    # Another transaction cancelled or finished the selected run. Never target a newer run.
    return _require_running(db.scalar(target)), False
