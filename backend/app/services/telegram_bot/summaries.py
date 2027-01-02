from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.sync_execution import SyncExecution
from app.models.sync_task import SyncTask
from app.models.sync_task_drama_link import SyncTaskDramaLink
from app.models.task import Task
from app.models.task_execution import TaskExecution
from app.services.sync.queries import SyncTaskView
from app.services.telegram_bot.session_store import load_json_object as _loads


def dump_dt(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def task_execution_summary(execution: TaskExecution | None) -> dict[str, Any] | None:
    if execution is None:
        return None
    return {
        "id": int(execution.id),
        "status": str(execution.status or ""),
        "stage": str(getattr(execution, "stage", "") or "") or None,
        "message": str(execution.message or "") or None,
        "started_at": dump_dt(execution.started_at),
        "finished_at": dump_dt(execution.finished_at),
    }


def sync_execution_summary(execution: SyncExecution | None) -> dict[str, Any] | None:
    if execution is None:
        return None
    return {
        "id": int(execution.id),
        "status": str(execution.status or ""),
        "stage": str(execution.stage or "") or None,
        "message": str(execution.message or "") or None,
        "started_at": dump_dt(execution.started_at),
        "finished_at": dump_dt(execution.finished_at),
        "cancel_requested_at": dump_dt(getattr(execution, "cancel_requested_at", None)),
    }


def task_to_dict(db: Session, task: Task) -> dict[str, Any]:
    sync_task_uids = db.execute(select(SyncTaskDramaLink.sync_task_uid).where(SyncTaskDramaLink.task_uid == str(task.task_uid))).scalars().all()
    sync_uid_list = [str(x) for x in sync_task_uids if x]
    sync_name_map: dict[str, str] = {}
    if sync_uid_list:
        rows = db.execute(select(SyncTask.uid, SyncTask.name).where(SyncTask.uid.in_(sync_uid_list))).all()
        sync_name_map = {str(uid): str(name or uid) for uid, name in rows if uid}
    latest_execution = max(task.executions, key=lambda x: x.id, default=None)
    return {
        "id": int(task.id),
        "task_uid": str(task.task_uid),
        "task_type": str(task.task_type or ""),
        "taskname": str(task.taskname or ""),
        "shareurl": str(task.shareurl or ""),
        "savepath": str(task.savepath or ""),
        "pattern": task.pattern,
        "replace": task.replace,
        "ignore_extension": bool(task.ignore_extension),
        "account_name": task.account_name,
        "tmdb_id": task.tmdb_id,
        "tmdb_media_type": task.tmdb_media_type,
        "enabled": bool(task.enabled),
        "addition": _loads(task.addition_json),
        "extra": _loads(task.extra_json),
        "sync_task_uids": sync_uid_list,
        "sync_task_names": [sync_name_map.get(uid, uid) for uid in sync_uid_list],
        "latest_execution": task_execution_summary(latest_execution),
        "created_at": dump_dt(task.created_at),
        "updated_at": dump_dt(task.updated_at),
    }


def sync_task_to_dict(view: SyncTaskView) -> dict[str, Any]:
    task = view.task
    return {
        "id": int(task.id),
        "uid": str(task.uid),
        "name": str(task.name or ""),
        "enabled": bool(task.enabled),
        "source": {"type": str(task.source_type or ""), "path": str(task.source_path or "")},
        "target": {"type": str(task.target_type or ""), "path": str(task.target_path or "")},
        "mode": str(task.mode or ""),
        "strategy": _loads(task.strategy_json),
        "addition": _loads(task.addition_json),
        "drama_task_uids": view.drama_task_uids,
        "drama_task_names": view.drama_task_names,
        "latest_execution": sync_execution_summary(view.latest_execution),
        "created_at": dump_dt(task.created_at),
        "updated_at": dump_dt(task.updated_at),
    }
