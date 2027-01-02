from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.extensions.runtime.account_manager import DatabaseAccountManager
from app.models.task import Task


def task_to_dict(task: Task) -> dict[str, Any]:
    return {
        'task_uid': task.task_uid,
        'task_type': task.task_type,
        'taskname': task.taskname,
        'shareurl': task.shareurl,
        'savepath': task.savepath,
        'pattern': task.pattern or '',
        'replace': task.replace or '',
        'ignore_extension': task.ignore_extension,
        'account_name': task.account_name,
        'tmdb_id': task.tmdb_id,
        'tmdb_media_type': task.tmdb_media_type,
        'enabled': task.enabled,
        'addition': json.loads(task.addition_json) if task.addition_json else {},
        'extra': json.loads(task.extra_json) if task.extra_json else {},
    }


def prepare_task(db: Session, task: Task) -> dict[str, Any]:
    task_data = task_to_dict(task)
    try:
        from app.services.magic_regex import get_enabled_magic_regex_map

        task_data["magic_regex"] = get_enabled_magic_regex_map(db)
    except Exception:
        task_data["magic_regex"] = {}

    try:
        from app.services.tmdb.settings import get_or_create_tmdb_setting

        get_or_create_tmdb_setting(db)
    except Exception:
        pass

    if str(getattr(task, "task_type", "") or "") == "drama":
        extra = task_data.get("extra") or {}
        runweek_mode = str(extra.get("runweek_mode") or "manual").strip().lower()
        tmdb_id = int(task_data.get("tmdb_id") or 0)
        tmdb_media_type = str(task_data.get("tmdb_media_type") or "").strip().lower()
        task_data["tmdb_configured"] = False
        task_data["tmdb_update_weekdays"] = []
        task_data["tmdb_episode_weekdays"] = []
        if runweek_mode == "auto" and tmdb_id > 0 and tmdb_media_type == "tv":
            try:
                from app.services.tmdb.cache import get_tmdb_detail_cached

                configured, _detail, update_weekdays, episode_weekdays, _row = get_tmdb_detail_cached(
                    db, media_type="tv", tmdb_id=tmdb_id
                )
                task_data["tmdb_configured"] = bool(configured)
                task_data["tmdb_update_weekdays"] = update_weekdays or []
                task_data["tmdb_episode_weekdays"] = episode_weekdays or []
            except Exception:
                pass
    return task_data


def select_adapter(db, manager, task_data, *, external):
    adapter = manager.get_adapter_for_task(task_data)
    if adapter is None and external:
        try:
            fallback = DatabaseAccountManager(db)
            fallback.init_for_tasks([task_data])
            adapter = fallback.get_adapter_for_task(task_data)
        except Exception:
            return None
    return adapter
