import json
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.extensions.runtime.execution_log import ExecutionLog
from app.models.task import Task
from app.extensions.runtime.task_executor import TaskExecutor
from app.schemas.task import TaskCreateIn
from app.services.notifications.sender import send_runtime
from app.services.notifications.task_notify import DRAMA_NOTIFY_TITLE, build_task_section
from app.services.sync.triggers import (
    should_trigger_linked_sync_for_drama_execution,
    trigger_linked_sync_tasks_async,
    trigger_sync_tasks_by_sync_uids,
)


def manual_runs(db, task, *, log=None, source=None):
    source = source or ('api.tasks.run.stream' if log else 'api.tasks.run')
    for execution in TaskExecutor(db).iter_runs(task, log=log):
        db.commit()
        db.refresh(execution)
        if task.task_type != 'drama':
            continue
        try:
            section, should_notify = build_task_section(task, execution)
            if should_notify:
                send_runtime(db, DRAMA_NOTIFY_TITLE, section)
        except Exception:
            pass
        if should_trigger_linked_sync_for_drama_execution(execution):
            trigger_linked_sync_tasks_async([str(task.task_uid or '')], source=source)
    return execution


def run_preview(db: Session, payload: TaskCreateIn, *, log: ExecutionLog):
    task_uid = (str(payload.task_uid or "").strip() or f"preview-{uuid.uuid4().hex}")
    wtask = Task(
        task_uid=task_uid,
        task_type=str(payload.task_type or "generic"),
        taskname=str(payload.taskname or ""),
        shareurl=str(payload.shareurl or ""),
        savepath=str(payload.savepath or ""),
        pattern=(str(payload.pattern) if payload.pattern is not None else None),
        replace=(str(payload.replace) if payload.replace is not None else None),
        ignore_extension=bool(payload.ignore_extension),
        account_name=(str(payload.account_name) if payload.account_name is not None else None),
        tmdb_id=(int(payload.tmdb_id) if payload.tmdb_id is not None else None),
        tmdb_media_type=(str(payload.tmdb_media_type) if payload.tmdb_media_type is not None else None),
        enabled=True,
        addition_json=json.dumps(payload.addition or {}, ensure_ascii=False),
        extra_json=json.dumps(payload.extra or {}, ensure_ascii=False),
    )
    wtask.id = 0
    execution = TaskExecutor(db).run_task(wtask, log=log, persist_execution=False)
    if str(getattr(wtask, "task_type", "") or "") == "drama":
        task_uid_for_sync = str(getattr(wtask, "task_uid", "") or "").strip()
        if should_trigger_linked_sync_for_drama_execution(execution):
            # 优先用 payload.sync_task_uids（前端透传，未保存时 DB 无关联记录）
            payload_sync_uids = getattr(payload, "sync_task_uids", None) or []
            if payload_sync_uids:
                trigger_sync_tasks_by_sync_uids(list(payload_sync_uids), source="api.tasks.run.stream.preview")
            # 已保存任务走关联链路：根据 shareurl 查找真实 uid
            elif task_uid_for_sync.startswith("preview-") and str(payload.shareurl or '').strip():
                existing = db.execute(select(Task.task_uid).where(Task.shareurl == str(payload.shareurl or "").strip())).scalars().first()
                if existing:
                    trigger_linked_sync_tasks_async([str(existing)], source="api.tasks.run.stream.preview")
            elif task_uid_for_sync and not task_uid_for_sync.startswith('preview-'):
                trigger_linked_sync_tasks_async([task_uid_for_sync], source="api.tasks.run.stream.preview")
    return execution
