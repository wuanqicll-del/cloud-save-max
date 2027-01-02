from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer, lazyload

from app.core.errors import not_found
from app.models.sync_execution import SyncExecution
from app.models.sync_execution_file import SyncExecutionFile
from app.models.sync_task import SyncTask
from app.models.sync_task_drama_link import SyncTaskDramaLink
from app.models.task import Task
from app.services.aggregate.plan import aggregate_roles


@dataclass(slots=True)
class SyncTaskView:
    task: SyncTask
    latest_execution: SyncExecution | None = None
    drama_task_uids: list[str] = field(default_factory=list)
    drama_task_names: list[str] = field(default_factory=list)
    aggregate_roles: list[dict[str, Any]] = field(default_factory=list)


def linked_drama_uids(db: Session, sync_task_uid: str) -> list[str]:
    query = select(SyncTaskDramaLink.task_uid).where(SyncTaskDramaLink.sync_task_uid == sync_task_uid)
    return [str(uid) for uid in db.scalars(query) if uid]


def _load_drama_links(db: Session, views: list[SyncTaskView], *, with_names: bool) -> None:
    by_uid = {view.task.uid: view for view in views if view.task.uid}
    if not by_uid:
        return
    link = SyncTaskDramaLink
    query = select(link.sync_task_uid, link.task_uid).where(link.sync_task_uid.in_(by_uid))
    if with_names:
        query = query.add_columns(Task.taskname).outerjoin(Task, Task.task_uid == link.task_uid)
    for row in db.execute(query):
        view = by_uid[row.sync_task_uid]
        if with_names:
            if not row.task_uid:
                continue
            view.drama_task_names.append(str(row.taskname or row.task_uid))
        view.drama_task_uids.append(str(row.task_uid))


def _latest_executions(db: Session, task_ids: list[int]) -> dict[int, SyncExecution]:
    if not task_ids:
        return {}
    latest_ids = (
        select(func.max(SyncExecution.id))
        .where(SyncExecution.sync_task_id.in_(task_ids))
        .group_by(SyncExecution.sync_task_id)
    )
    query = (
        select(SyncExecution)
        .where(SyncExecution.id.in_(latest_ids))
        .options(lazyload("*"), defer(SyncExecution.run_log))
    )
    return {row.sync_task_id: row for row in db.scalars(query)}


def _task_views(db: Session, *, offset: int = 0, limit: int | None = None, with_names: bool) -> list[SyncTaskView]:
    query = select(SyncTask).options(lazyload("*")).order_by(SyncTask.id.desc())
    if limit is not None:
        query = query.offset(offset).limit(limit)
    tasks = db.scalars(query).all()
    latest = _latest_executions(db, [task.id for task in tasks])
    views = [SyncTaskView(task, latest_execution=latest.get(task.id)) for task in tasks]
    _load_drama_links(db, views, with_names=with_names)
    return views


def list_sync_task_views(db: Session) -> list[SyncTaskView]:
    views = _task_views(db, with_names=False)
    roles = aggregate_roles(db)
    for view in views:
        view.aggregate_roles = roles.get(view.task.uid, [])
    return views


def sync_task_page(db: Session, *, page: int, page_size: int) -> tuple[list[SyncTaskView], int]:
    total = db.scalar(select(func.count(SyncTask.id)))
    offset = (page - 1) * page_size
    views = _task_views(db, offset=offset, limit=page_size, with_names=True)
    return views, total


def sync_task_detail(db: Session, task: SyncTask) -> SyncTaskView:
    latest = _latest_executions(db, [task.id]).get(task.id)
    view = SyncTaskView(task, latest_execution=latest)
    _load_drama_links(db, [view], with_names=True)
    return view


def _require_sync_task(db: Session, sync_task_id: int) -> None:
    if db.scalar(select(SyncTask.id).where(SyncTask.id == sync_task_id)) is None:
        raise not_found("SYNC_TASK_NOT_FOUND", "同步任务不存在")


def list_sync_executions(
    db: Session, sync_task_id: int, *, limit: int = 20, execution_id: int | None = None,
) -> list[SyncExecution]:
    _require_sync_task(db, sync_task_id)
    query = select(SyncExecution).options(lazyload('*')).where(SyncExecution.sync_task_id == sync_task_id)
    if execution_id is not None:
        query = query.where(SyncExecution.id == execution_id)
    if limit > 0:
        query = query.limit(limit)
    return list(db.scalars(query.order_by(SyncExecution.id.desc())))


def list_sync_execution_files(
    db: Session,
    sync_task_id: int,
    sync_execution_id: int,
    *,
    offset: int = 0,
    limit: int = 500,
) -> list[SyncExecutionFile]:
    _require_sync_task(db, sync_task_id)
    execution_id = db.scalar(select(SyncExecution.id).where(
        SyncExecution.id == sync_execution_id, SyncExecution.sync_task_id == sync_task_id
    ))
    if execution_id is None:
        raise not_found("SYNC_EXECUTION_NOT_FOUND", "同步执行不存在")
    q = (
        select(SyncExecutionFile)
        .where(SyncExecutionFile.sync_execution_id == sync_execution_id)
        .order_by(SyncExecutionFile.path.asc())
        .offset(max(0, int(offset)))
    )
    if int(limit) > 0:
        q = q.limit(int(limit))
    return db.execute(q).scalars().all()
