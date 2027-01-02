from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from app.db.session import SessionLocal
from app.extensions.runtime.sync_executor import SyncExecutor
from app.models.sync_execution import SyncExecution
from app.models.sync_task import SyncTask
from app.models.sync_task_drama_link import SyncTaskDramaLink
from app.services.sync.tasks import normalize_task_uids


logger = logging.getLogger(__name__)
_executor = ThreadPoolExecutor(max_workers=1)


def trigger_linked_sync_tasks_async(task_uids: list[str], *, source: str) -> None:
    uids = normalize_task_uids(task_uids)
    if not uids:
        return
    _executor.submit(_run_sync_tasks, uids, str(source or ""), linked=True)


def should_trigger_linked_sync_for_drama_execution(execution: object | None) -> bool:
    if execution is None or getattr(execution, '_aggregate', False):
        return False
    if str(getattr(execution, "status", "") or "") != "success":
        return False
    tree_summary = str(getattr(execution, "tree_summary", "") or "")
    if "无可转存文件" in tree_summary:
        return False
    run_log = str(getattr(execution, "run_log", "") or "")
    for m in re.finditer(r"saved_fids:\s*(\d+)", run_log):
        try:
            if int(m.group(1)) > 0:
                return True
        except Exception:
            continue
    return " -> " in tree_summary


def trigger_sync_tasks_by_sync_uids(sync_task_uids: list[str], *, source: str) -> None:
    if sync_task_uids:
        _executor.submit(_run_sync_tasks, list(sync_task_uids), str(source or ""), linked=False)


def _run_sync_tasks(uids: list[str], source: str, *, linked: bool) -> None:
    try:
        with SessionLocal() as db:
            owners: dict[str, list[str]] = {}
            sync_uids = uids
            if linked:
                links = db.execute(select(SyncTaskDramaLink.sync_task_uid, SyncTaskDramaLink.task_uid)
                                   .where(SyncTaskDramaLink.task_uid.in_(uids)))
                for sync_uid, drama_uid in links:
                    owners.setdefault(sync_uid, []).append(drama_uid)
                sync_uids = list(owners)
                if not sync_uids:
                    return

            tasks = (
                db.execute(
                    select(SyncTask.id, SyncTask.uid, SyncTask.name)
                    .where(SyncTask.uid.in_(sync_uids), SyncTask.enabled.is_(True))
                    .order_by(SyncTask.id.asc())
                )
                .all()
            )

        for task_id, task_uid, task_name in tasks:
            with SessionLocal() as tdb:
                running = tdb.scalar(select(SyncExecution.id).where(
                    SyncExecution.sync_task_id == int(task_id),
                    SyncExecution.status == "running",
                    SyncExecution.finished_at.is_(None),
                ).limit(1))
                if running is not None:
                    continue
                try:
                    task = tdb.get(SyncTask, int(task_id))
                    if task is None or task.uid != task_uid:
                        continue
                    SyncExecutor(tdb).run_sync_task(task, drama_uids=owners[task_uid] if linked else None)
                except Exception as e:
                    tdb.rollback()
                    error = str(e).strip() or type(e).__name__
                    if linked:
                        logger.warning("同步任务执行失败 sync_task_id=%s uid=%s name=%s err=%s", task_id, task_uid, task_name, error)
                    else:
                        logger.warning("同步任务执行失败 uid=%s name=%s err=%s", task_uid, task_name, error)
    except Exception as e:
        if linked:
            logger.exception("关联同步任务触发异常 source=%s err=%s", source, str(e).strip() or type(e).__name__)
        else:
            logger.exception("直接触发同步任务异常 sync_uids=%s source=%s err=%s", uids, source, str(e).strip() or type(e).__name__)
