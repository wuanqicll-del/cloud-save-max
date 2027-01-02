from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.db.session import SessionLocal

from app.models.tmdb_cache_scheduler_setting import TMDBCacheSchedulerSetting
from app.services.scheduler_validation import apply_schedule
from app.services.tmdb.cache import purge_cold_cache, refresh_expired_cache, refresh_linked_tasks

logger = logging.getLogger(__name__)


DEFAULT_TMDB_CACHE_SCHEDULER_SETTING_ID = 1


def get_or_create_tmdb_cache_scheduler_setting(db: Session) -> TMDBCacheSchedulerSetting:
    item = db.get(TMDBCacheSchedulerSetting, DEFAULT_TMDB_CACHE_SCHEDULER_SETTING_ID)
    if item is not None:
        return item
    item = TMDBCacheSchedulerSetting(id=DEFAULT_TMDB_CACHE_SCHEDULER_SETTING_ID)
    db.add(item)
    db.flush()
    return item


def update_tmdb_cache_scheduler_setting(
    db: Session,
    *,
    enabled: bool | None = None,
    crontab: str | None = None,
    timezone: str | None = None,
    max_items_per_run: int | None = None,
    only_refresh_linked_tasks: bool | None = None,
    retention_days: int | None = None,
) -> TMDBCacheSchedulerSetting:
    item = get_or_create_tmdb_cache_scheduler_setting(db)
    apply_schedule(item, enabled=enabled, crontab=crontab, timezone=timezone)
    if max_items_per_run is not None:
        item.max_items_per_run = max(1, int(max_items_per_run))
    if only_refresh_linked_tasks is not None:
        item.only_refresh_linked_tasks = only_refresh_linked_tasks
    if retention_days is not None:
        item.retention_days = max(1, int(retention_days))
    db.flush()
    return item


def run_tmdb_cache_refresh() -> None:
    with SessionLocal() as db:
        setting = get_or_create_tmdb_cache_scheduler_setting(db)
        db.commit()
        db.refresh(setting)

        max_items = int(getattr(setting, "max_items_per_run", 200) or 200)
        only_linked = bool(getattr(setting, "only_refresh_linked_tasks", True))
        retention_days = int(getattr(setting, "retention_days", 60) or 60)

        try:
            if only_linked:
                refresh_linked_tasks(db, enabled_only=True, max_items=max_items, force=True)
            else:
                refresh_expired_cache(db, max_items=max_items, force=True)
            purge_cold_cache(db, retention_days=retention_days)
            db.commit()
        except Exception as e:
            db.rollback()
            logger.warning(
                "TMDB 缓存定时刷新执行失败 only_refresh_linked_tasks=%s max_items_per_run=%s retention_days=%s err=%s",
                only_linked,
                max_items,
                retention_days,
                str(e),
            )
