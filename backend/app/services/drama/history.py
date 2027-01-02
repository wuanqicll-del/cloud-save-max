"""Bounded read models for task lists and execution details."""
from __future__ import annotations

from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, defer, lazyload

from app.models.drive_account import DriveAccount
from app.models.task import Task
from app.models.task_execution import TaskExecution
from app.models.task_savepath_snapshot import TaskSavepathSnapshot
from app.services.drama.snapshots import snapshot_matches_destination

HistoryMode = Literal['none', 'latest', 'dashboard', 'full']


def list_tasks(db: Session) -> list[Task]:
    return db.scalars(select(Task).options(lazyload(Task.executions)).order_by(Task.id.desc())).all()


def recent_task_executions(db: Session, task_ids: list[int], *, limit: int, fields: tuple = ()) -> dict[int, list]:
    if not task_ids or limit <= 0:
        return {}
    # Keep partial history separate from the delete-orphan relationship.
    ex = TaskExecution
    order = (ex.started_at.desc(), ex.id.desc())
    query = select(ex.id, ex.task_id, ex.status, ex.started_at, ex.message, *fields)
    if len(task_ids) == 1:
        query = query.where(ex.task_id == task_ids[0]).order_by(*order).limit(limit)
    else:
        # One bounded index lookup per task instead of ranking every historical row.
        ids = select(ex.id).where(ex.task_id == Task.id).correlate(Task).order_by(*order).limit(limit)
        query = (query.select_from(Task).join(ex, ex.id.in_(ids))
                 .where(Task.id.in_(task_ids)).order_by(ex.task_id, *order))
    grouped = {}
    for row in db.execute(query):
        grouped.setdefault(row.task_id, []).append(row)
    return grouped


def list_history(db: Session, items: list[Task], history: HistoryMode) -> dict[int, list]:
    if history == 'none':
        return {}
    fields = ()
    if history == 'dashboard':
        fields = (TaskExecution.adapter_snapshot,)
    elif history == 'full':
        fields = (TaskExecution.finished_at, TaskExecution.tree_summary, TaskExecution.stage, TaskExecution.run_log,
                  TaskExecution.adapter_snapshot, TaskExecution.plugins_snapshot)
    ids = [item.id for item in items if item.id > 0 and (history == 'full' or item.task_type == 'drama')]
    return recent_task_executions(db, ids, limit=1 if history == 'latest' else 3, fields=fields)


def execution_history(db: Session, task_id: int, *, latest_log: bool, execution_id: int | None):
    if execution_id is not None:
        ex = TaskExecution
        row = db.execute(select(ex.id, ex.task_id, ex.status, ex.started_at, ex.finished_at, ex.stage, ex.message)
                         .where(ex.task_id == task_id, ex.id == execution_id)).first()
        return [row] if row else []
    fields = (TaskExecution.stage, TaskExecution.run_log) if latest_log else (TaskExecution.tree_summary,)
    rows = recent_task_executions(db, [task_id], limit=1 if latest_log else 3, fields=fields)
    return rows.get(task_id, [])


def load_savepath_snapshot_map(db: Session, items: list[object]) -> dict[str, TaskSavepathSnapshot]:
    destinations = {t.task_uid: (t.savepath, t.account_name) for t in items if t.task_type == 'drama' and t.task_uid}
    if not destinations:
        return {}
    try:
        rows = db.execute(select(TaskSavepathSnapshot, DriveAccount.name)
                          .options(defer(TaskSavepathSnapshot.files_json))
                          .outerjoin(DriveAccount, DriveAccount.id == TaskSavepathSnapshot.drive_account_id)
                          .where(TaskSavepathSnapshot.task_uid.in_(list(destinations)))).all()
    except Exception:
        return {}
    return {s.task_uid: s for s, account in rows
            if snapshot_matches_destination(*destinations[s.task_uid], s.savepath, account)}
