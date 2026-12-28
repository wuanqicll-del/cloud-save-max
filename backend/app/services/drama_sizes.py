"""Minimum file sizes shared by drama tasks, share filters and templates."""
from __future__ import annotations

import json
import logging
import re
from decimal import Decimal

from app.core.errors import bad_request

_UNITS = {'': 1, 'K': 1024, 'M': 1024**2, 'G': 1024**3, 'T': 1024**4}


def _thresholds(value) -> dict[int, str]:
    text = str(value or '').strip()
    if not text:
        return {}
    if len(text) > 256:
        raise bad_request('MIN_SIZE_INVALID', '最小文件大小最多 256 个字符')
    thresholds = {}
    for part in re.split('[,，]', text):
        token = part.strip()
        match = re.fullmatch(r'([0-9]+(?:\.[0-9]*)?|\.[0-9]+)\s*([KMGT]?)B?', token.upper())
        if not match:
            raise bad_request('MIN_SIZE_INVALID', '最小文件大小格式错误，请用逗号分隔，如 3g, 1.5g, 800m')
        size = int(Decimal(match[1]) * _UNITS[match[2]])
        thresholds.setdefault(size, token)
    return thresholds


def size_steps(value) -> list[str]:
    thresholds = _thresholds(value)
    return [thresholds[key] for key in sorted(thresholds, reverse=True)]


def min_size_bytes(value) -> int:
    return max(_thresholds(value), default=0)


def task_sizes(task) -> list[str]:
    return size_steps(json.loads(task.addition_json or '{}').get('min_size'))


def caught_up(db, task) -> bool:
    """Compare the saved drive snapshot, never the provisional Quark manifest."""
    from sqlalchemy import select
    from app.models.task_savepath_snapshot import TaskSavepathSnapshot
    from app.services.drama_update_progress import resolve_tmdb_latest_aired_episode
    from app.services.tmdb_cache import get_tmdb_detail_cached

    if not task.tmdb_id or task.tmdb_media_type != 'tv':
        return False
    saved = db.execute(select(TaskSavepathSnapshot.saved_latest_season, TaskSavepathSnapshot.saved_latest_episode)
                       .where(TaskSavepathSnapshot.task_uid == task.task_uid)).first()
    if not saved or not saved[1]:
        return False
    try:
        _, detail, *_ = get_tmdb_detail_cached(db, media_type='tv', tmdb_id=task.tmdb_id)
        season, episode, _ = resolve_tmdb_latest_aired_episode(detail)
    except Exception:
        logging.getLogger(__name__).warning('无法确认 TMDB 最新集数，按剩余档位执行 task_id=%s', task.id, exc_info=True)
        return False
    return bool(season and episode and (saved[0] or 0, saved[1]) >= (season, episode))
