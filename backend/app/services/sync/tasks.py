from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, lazyload

from app.core.errors import bad_request, not_found
from app.models.sync_execution import SyncExecution
from app.models.sync_execution_file import SyncExecutionFile
from app.models.sync_task import SyncTask
from app.models.sync_task_drama_link import SyncTaskDramaLink
from app.models.sync_task_lock import SyncTaskLock
from app.services.aggregate.plan import aggregate_roles, edit_stage, stage_for_edit
from app.services.sync.source_cleanup import discard_sync_cleanup
from app.services.sync.task_writes import apply_sync_changes, create_sync_task, normalize_task_uids


def get_sync_task(db: Session, sync_task_id: int) -> SyncTask:
    task = db.scalar(select(SyncTask).options(lazyload('*')).where(SyncTask.id == sync_task_id))
    if task is None:
        raise not_found("SYNC_TASK_NOT_FOUND", "同步任务不存在")
    return task


def update_sync_task(db: Session, sync_task_id: int, **payload: Any) -> SyncTask:
    task = get_sync_task(db, sync_task_id)
    role = stage_for_edit(db, task.uid)
    if role is not None:
        return edit_stage(db, task, role, payload)
    return apply_sync_changes(db, task, payload)


def require_idle_sync_tasks(db: Session, ids: list[int]) -> None:
    if ids and (db.scalar(select(SyncTaskLock.sync_task_id).where(SyncTaskLock.sync_task_id.in_(ids)))
                or db.scalar(select(SyncExecution.id).where(SyncExecution.sync_task_id.in_(ids), SyncExecution.status == 'running'))):
        raise bad_request('SYNC_TASK_RUNNING', '同步任务正在运行，结束后再删除')


def delete_sync_task(db: Session, sync_task_id: int) -> None:
    # Serialize the ownership and activity checks with new runs, including on SQLite without FK cascades.
    locked = db.execute(update(SyncTask).where(SyncTask.id == sync_task_id)
                        .values(updated_at=SyncTask.updated_at).execution_options(synchronize_session=False))
    if not locked.rowcount:
        raise not_found('SYNC_TASK_NOT_FOUND', '同步任务不存在')
    task = get_sync_task(db, sync_task_id)
    if task.uid in aggregate_roles(db):
        raise bad_request('AGGREGATE_LINKED', '该阶段仍被聚合追剧使用，请先解除关联')
    require_idle_sync_tasks(db, [sync_task_id])
    executions = select(SyncExecution.id).where(SyncExecution.sync_task_id == sync_task_id)
    db.execute(delete(SyncExecutionFile).where(SyncExecutionFile.sync_execution_id.in_(executions)))
    discard_sync_cleanup(db, task.uid)
    db.query(SyncTaskDramaLink).filter(SyncTaskDramaLink.sync_task_uid == str(task.uid)).delete(synchronize_session=False)
    db.delete(task)
    db.flush()
