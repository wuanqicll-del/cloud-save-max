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


logger = logging.getLogger(__name__)
_executor = ThreadPoolExecutor(max_workers=1)


def trigger_linked_sync_tasks_async(task_uids: list[str], *, source: str) -> None:
    uids = _normalize_task_uids(task_uids)
    if not uids:
        return
    if logger.isEnabledFor(logging.DEBUG):
        pass
    _executor.submit(_run_linked_sync_tasks, uids, str(source or ""))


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
    if " -> " in tree_summary:
        return True
    return False


def _normalize_task_uids(values: list[str] | None) -> list[str]:
    if not values:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for raw in values:
        uid = str(raw or "").strip()
        if not uid or uid in seen:
            continue
        seen.add(uid)
        out.append(uid)
    return out


def _run_linked_sync_tasks(task_uids: list[str], source: str) -> None:
    try:
        with SessionLocal() as db:
            links = db.execute(select(SyncTaskDramaLink.sync_task_uid, SyncTaskDramaLink.task_uid)
                               .where(SyncTaskDramaLink.task_uid.in_(task_uids))).all()
            owners: dict[str, list[str]] = {}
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
            if not tasks:
                return

        skipped = 0
        failed = 0
        success = 0

        for task_id, task_uid, task_name in tasks:
            with SessionLocal() as tdb:
                running = (
                    tdb.execute(
                        select(SyncExecution.id).where(
                            SyncExecution.sync_task_id == int(task_id),
                            SyncExecution.status == "running",
                            SyncExecution.finished_at.is_(None),
                        )
                    )
                    .scalars()
                    .first()
                )
                if running is not None:
                    skipped += 1
                    continue
                try:
                    task = tdb.get(SyncTask, int(task_id))
                    if task is None:
                        skipped += 1
                        continue
                    execution = SyncExecutor(tdb).run_sync_task(task, drama_uids=owners[task_uid])
                    success += 1
                except Exception as e:
                    failed += 1
                    tdb.rollback()
                    logger.warning(
                        "同步任务执行失败 sync_task_id=%s uid=%s name=%s err=%s",
                        task_id,
                        task_uid,
                        task_name,
                        str(e).strip() or type(e).__name__,
                    )

    except Exception as e:
        logger.exception("关联同步任务触发异常 source=%s err=%s", source, str(e).strip() or type(e).__name__)


def trigger_sync_tasks_by_sync_uids(sync_task_uids: list[str], *, source: str) -> None:
    """直接按同步任务 uid 触发同步任务，不依赖 SyncTaskDramaLink 关联表。"""
    if not sync_task_uids:
        return
    _executor.submit(_run_sync_tasks_by_uids, list(sync_task_uids), str(source or ""))


def _run_sync_tasks_by_uids(sync_uids: list[str], source: str) -> None:
    try:
        with SessionLocal() as db:
            tasks = (
                db.execute(
                    select(SyncTask.id, SyncTask.uid, SyncTask.name)
                    .where(SyncTask.uid.in_(sync_uids), SyncTask.enabled.is_(True))
                    .order_by(SyncTask.id.asc())
                )
                .all()
            )
            if not tasks:
                return

        for task_id, task_uid, task_name in tasks:
            with SessionLocal() as tdb:
                running = (
                    tdb.execute(
                        select(SyncExecution.id).where(
                            SyncExecution.sync_task_id == int(task_id),
                            SyncExecution.status == "running",
                            SyncExecution.finished_at.is_(None),
                        )
                    )
                    .scalars()
                    .first()
                )
                if running is not None:
                    continue
                try:
                    task = tdb.get(SyncTask, int(task_id))
                    if task is None:
                        continue
                    execution = SyncExecutor(tdb).run_sync_task(task)
                except Exception as e:
                    tdb.rollback()
                    logger.warning("同步任务执行失败 uid=%s name=%s err=%s", task_uid, task_name, str(e).strip() or type(e).__name__)
    except Exception as e:
        logger.exception("直接触发同步任务异常 sync_uids=%s source=%s err=%s", sync_uids, source, str(e).strip() or type(e).__name__)
