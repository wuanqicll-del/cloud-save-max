"""Batch selection and execution for the drama scheduler."""
from __future__ import annotations

import json
import logging
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.db.session import SessionLocal, is_sqlite_locked_error
from app.extensions.runtime.account_manager import DatabaseAccountManager
from app.extensions.runtime.plugin_loader import sync_plugin_definitions
from app.extensions.runtime.task_executor import TaskExecutor
from app.extensions.runtime.task_executor.plugins import run_drama_plugins
from app.models.drive_account import DriveAccount
from app.models.task import Task
from app.models.task_savepath_snapshot import TaskSavepathSnapshot
from app.services.drama.progress import load_aired_progress
from app.services.drama.snapshots import snapshot_matches_destination
from app.services.drama.tmdb_status import load_tmdb_payload_map
from app.services.notifications.sender import send_runtime
from app.services.notifications.task_notify import DRAMA_NOTIFY_TITLE, build_task_section
from app.services.sync.triggers import (
    should_trigger_linked_sync_for_drama_execution,
    trigger_linked_sync_tasks_async,
)

logger = logging.getLogger(__name__)


def _pending_tasks():
    pending = []
    task_payloads: list[dict[str, Any]] = []
    with SessionLocal() as db:
        try:
            sync_plugin_definitions(db)
            db.commit()
        except Exception:
            db.rollback()
        rows = db.execute(
            select(Task.id, Task.task_uid, Task.account_name, Task.shareurl, Task.task_type,
                   Task.tmdb_media_type, Task.tmdb_id, Task.extra_json, Task.savepath,
                   TaskSavepathSnapshot.savepath.label('snapshot_path'), DriveAccount.name.label('snapshot_account'),
                   TaskSavepathSnapshot.saved_latest_season, TaskSavepathSnapshot.saved_latest_episode)
            .outerjoin(TaskSavepathSnapshot, TaskSavepathSnapshot.task_uid == Task.task_uid)
            .outerjoin(DriveAccount, DriveAccount.id == TaskSavepathSnapshot.drive_account_id)
            .where(Task.enabled.is_(True), Task.task_type == "drama").order_by(Task.id.asc())
        ).all()
        # Use the same local payloads as the task list, without triggering a TMDB refresh.
        try:
            cached = load_tmdb_payload_map(db, rows)
        except Exception:
            logger.warning('无法读取追剧进度，按原计划执行', exc_info=True)
            cached = {}
        for row in rows:
            progress = load_aired_progress(db, row, cached=cached)
            if (row.saved_latest_season and row.saved_latest_episode and snapshot_matches_destination(
                    row.savepath, row.account_name, row.snapshot_path, row.snapshot_account)):
                try:
                    extra = json.loads(row.extra_json or '{}')
                    saved = (int(row.saved_latest_season), int(row.saved_latest_episode))
                    # The drive may already be current while the previous batch still needs library sync.
                    if (isinstance(extra, dict) and '_aggregate_pending' not in extra
                            and min(saved) > 0 and progress.reached(*saved)):
                        continue
                except (TypeError, ValueError, OverflowError):
                    pass
            pending.append((int(row.id), progress))
            task_payloads.append({"task_uid": row.task_uid, "account_name": row.account_name, "shareurl": row.shareurl})
    return pending, task_payloads


def _prepare_accounts(task_payloads):
    account_manager = None
    if task_payloads:
        try:
            with SessionLocal() as adb:
                account_manager = DatabaseAccountManager(adb)
            if account_manager is not None:
                account_manager.init_for_tasks(task_payloads)
        except Exception:
            account_manager = None
    return account_manager


def run_drama_tasks() -> None:
    pending, task_payloads = _pending_tasks()
    account_manager = _prepare_accounts(task_payloads)
    sections: list[str] = []
    success_task_uids: list[str] = []
    plugin_candidates: list[object] = []

    for task_id, progress in pending:
        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            with SessionLocal() as db:
                try:
                    task = db.get(Task, int(task_id))
                    if task is None:
                        break
                    executor = TaskExecutor(db)
                    for execution in executor.iter_runs(
                        task,
                        progress=progress,
                        account_manager=account_manager,
                        init_account_for_task=False,
                        defer_plugins=True,
                        keep_runtime_tree=True,
                    ):
                        try:
                            section, should_notify = build_task_section(task, execution)
                            if should_notify and section:
                                sections.append(section)
                        except Exception:
                            pass
                        try:
                            if should_trigger_linked_sync_for_drama_execution(execution):
                                uid = str(getattr(task, "task_uid", "") or "").strip()
                                if uid:
                                    success_task_uids.append(uid)
                        except Exception:
                            pass
                        transferred = execution.status == 'success' or getattr(execution, '_aggregate_submitted', False)
                        if transferred and getattr(execution, '_has_new_files', False):
                            plugin_candidates.append(execution)
                    db.commit()
                    break
                except OperationalError as exc:
                    db.rollback()
                    if attempt < max_attempts and is_sqlite_locked_error(exc):
                        time.sleep(0.2 * attempt)
                        continue
                    logger.warning("追剧任务调度执行异常 task_id=%s err=%s", task_id, str(exc))
                    break
                except Exception as exc:
                    db.rollback()
                    logger.warning("追剧任务调度执行失败 task_id=%s err=%s", task_id, str(exc))
                    break

    with SessionLocal() as db:
        if sections:
            try:
                send_runtime(db, DRAMA_NOTIFY_TITLE, "\n\n".join(sections))
                db.commit()
            except Exception:
                db.rollback()
    if success_task_uids:
        trigger_linked_sync_tasks_async(success_task_uids, source="scheduler.run_drama_tasks")
    run_drama_plugins(plugin_candidates)
