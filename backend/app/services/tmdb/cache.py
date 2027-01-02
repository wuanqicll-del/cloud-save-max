from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, exists, func, or_, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.task import Task
from app.models.tmdb_media_cache import TMDBMediaCache
from app.services.tmdb.settings import get_or_create_tmdb_setting, get_tmdb_runtime_config
from app.thirdparty.tmdb_client import TMDBClient
from app.services.tmdb.details import (
    MediaType,
    compute_expires_at,
    extract_summary,
    fetch_tmdb_detail,
    infer_tv_episode_weekdays_from_details,
)


_executor = ThreadPoolExecutor(max_workers=4)
_lock_timeout = timedelta(minutes=10)


def _now() -> datetime:
    return datetime.now()


def _touch_last_accessed_at_best_effort(*, row_id: int, accessed_at: datetime) -> None:
    if row_id <= 0:
        return
    for attempt in range(1, 4):
        try:
            with SessionLocal() as db:
                db.execute(
                    update(TMDBMediaCache)
                    .where(TMDBMediaCache.id == int(row_id))
                    .values(last_accessed_at=accessed_at)
                )
                db.commit()
            return
        except OperationalError as exc:
            if "database is locked" in str(exc).lower() and attempt < 3:
                import time

                time.sleep(0.05 * attempt)
                continue
            return
        except Exception:
            return


def _load_json(payload: str | None) -> Any:
    if not payload:
        return None
    try:
        return json.loads(payload)
    except Exception:
        return None


def _dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False)


def _get_runtime_tmdb_config(db: Session) -> tuple[bool, str, str, str]:
    setting = get_or_create_tmdb_setting(db)
    cfg = get_tmdb_runtime_config(setting)
    api_key = str(cfg.get("api_key") or "").strip()
    if not api_key:
        return False, "", "", ""
    language = str(cfg.get("language") or "zh-CN").strip() or "zh-CN"
    poster_language = str(cfg.get("poster_language") or "zh-CN").strip() or "zh-CN"
    return True, api_key, language, poster_language


def _new_tmdb_client(*, api_key: str, language: str) -> TMDBClient:
    return TMDBClient(api_key, language=language)


def _get_cache_row(db: Session, *, media_type: MediaType, tmdb_id: int, language: str, poster_language: str) -> TMDBMediaCache | None:
    return (
        db.execute(
            select(TMDBMediaCache).where(
                TMDBMediaCache.media_type == media_type,
                TMDBMediaCache.tmdb_id == tmdb_id,
                TMDBMediaCache.language == language,
                TMDBMediaCache.poster_language == poster_language,
            )
        )
        .scalars()
        .first()
    )


def _try_acquire_refresh_lock(db: Session, *, row_id: int, now: datetime) -> bool:
    deadline = now - _lock_timeout
    stmt = (
        update(TMDBMediaCache)
        .where(
            TMDBMediaCache.id == row_id,
            or_(
                TMDBMediaCache.refresh_in_progress.is_(False),
                TMDBMediaCache.refresh_started_at.is_(None),
                TMDBMediaCache.refresh_started_at < deadline,
            ),
        )
        .values(refresh_in_progress=True, refresh_started_at=now)
    )
    res = db.execute(stmt)
    return bool(getattr(res, "rowcount", 0))


def _release_refresh_lock(db: Session, *, row_id: int) -> None:
    db.execute(
        update(TMDBMediaCache)
        .where(TMDBMediaCache.id == row_id)
        .values(refresh_in_progress=False, refresh_started_at=None)
    )


def refresh_tmdb_detail_sync(
    db: Session,
    *,
    media_type: MediaType,
    tmdb_id: int,
    language: str,
    poster_language: str,
    force: bool = False,
) -> tuple[TMDBMediaCache | None, dict[str, Any] | None, list[int], list[int]]:
    now = _now()
    row = _get_cache_row(db, media_type=media_type, tmdb_id=tmdb_id, language=language, poster_language=poster_language)
    if row is None:
        row = TMDBMediaCache(media_type=media_type, tmdb_id=tmdb_id, language=language, poster_language=poster_language)
        db.add(row)
        db.flush()

    if not force and row.expires_at is not None and row.expires_at > now and row.payload_json:
        payload = _load_json(row.payload_json)
        stored = _load_json(row.update_weekdays_json) if row.update_weekdays_json else None
        update_weekdays = stored if isinstance(stored, list) else []
        episode_weekdays = (
            infer_tv_episode_weekdays_from_details(payload) if isinstance(payload, dict) and media_type == "tv" else []
        )
        return row, payload if isinstance(payload, dict) else None, update_weekdays, episode_weekdays

    configured, api_key, _, _ = _get_runtime_tmdb_config(db)
    if not configured:
        return row, None, [], []
    client = _new_tmdb_client(api_key=api_key, language=language)

    if not _try_acquire_refresh_lock(db, row_id=row.id, now=now):
        payload = _load_json(row.payload_json)
        stored = _load_json(row.update_weekdays_json) if row.update_weekdays_json else None
        update_weekdays = stored if isinstance(stored, list) else []
        episode_weekdays = (
            infer_tv_episode_weekdays_from_details(payload) if isinstance(payload, dict) and media_type == "tv" else []
        )
        return row, payload if isinstance(payload, dict) else None, update_weekdays, episode_weekdays

    try:
        details, update_weekdays, episode_weekdays = fetch_tmdb_detail(
            client, media_type=media_type, tmdb_id=tmdb_id, language=language, poster_language=poster_language
        )
        if details is None:
            row.last_error = None
            row.fail_count = 0
            row.fetched_at = now
            row.expires_at = compute_expires_at({}, media_type=media_type, now=now, fail_count=0)
            db.flush()
            return row, None, [], []

        summary = extract_summary(details, media_type=media_type)
        row.payload_json = _dump_json(details)
        row.update_weekdays_json = _dump_json(update_weekdays)
        row.fetched_at = now
        row.expires_at = compute_expires_at(details, media_type=media_type, now=now, fail_count=0)
        row.fail_count = 0
        row.last_error = None
        for k, v in summary.items():
            setattr(row, k, v)
        db.flush()
        return row, details, update_weekdays, episode_weekdays
    except Exception as e:
        row.fail_count = int(row.fail_count or 0) + 1
        row.last_error = str(e)
        row.expires_at = compute_expires_at({}, media_type=media_type, now=now, fail_count=row.fail_count)
        db.flush()
        payload = _load_json(row.payload_json)
        stored = _load_json(row.update_weekdays_json) if row.update_weekdays_json else None
        update_weekdays = stored if isinstance(stored, list) else []
        episode_weekdays = (
            infer_tv_episode_weekdays_from_details(payload) if isinstance(payload, dict) and media_type == "tv" else []
        )
        return row, payload if isinstance(payload, dict) else None, update_weekdays, episode_weekdays
    finally:
        _release_refresh_lock(db, row_id=row.id)


def _refresh_tmdb_detail_background(media_type: MediaType, tmdb_id: int, language: str, poster_language: str) -> None:
    with SessionLocal() as db:
        row = _get_cache_row(db, media_type=media_type, tmdb_id=tmdb_id, language=language, poster_language=poster_language)
        if row is None:
            refresh_tmdb_detail_sync(db, media_type=media_type, tmdb_id=tmdb_id, language=language, poster_language=poster_language, force=True)
            db.commit()
            return
        refresh_tmdb_detail_sync(db, media_type=media_type, tmdb_id=tmdb_id, language=language, poster_language=poster_language, force=True)
        db.commit()


def trigger_refresh_async(db: Session, *, media_type: MediaType, tmdb_id: int, language: str, poster_language: str) -> None:
    row = _get_cache_row(db, media_type=media_type, tmdb_id=tmdb_id, language=language, poster_language=poster_language)
    if row is None:
        return
    now = _now()
    if row.refresh_in_progress and row.refresh_started_at and row.refresh_started_at > (now - _lock_timeout):
        return
    _executor.submit(_refresh_tmdb_detail_background, media_type, tmdb_id, language, poster_language)


def get_tmdb_detail_cached(
    db: Session,
    *,
    media_type: MediaType,
    tmdb_id: int,
    force_refresh: bool = False,
) -> tuple[bool, dict[str, Any] | None, list[int], list[int], TMDBMediaCache | None]:
    configured, _, language, poster_language = _get_runtime_tmdb_config(db)
    if not configured:
        return False, None, [], [], None

    now = _now()
    row = _get_cache_row(db, media_type=media_type, tmdb_id=tmdb_id, language=language, poster_language=poster_language)
    if row is not None:
        try:
            row.last_accessed_at = now
        except Exception:
            pass
        _touch_last_accessed_at_best_effort(row_id=int(getattr(row, "id", 0) or 0), accessed_at=now)
        if force_refresh:
            row2, details, update_weekdays, episode_weekdays = refresh_tmdb_detail_sync(
                db,
                media_type=media_type,
                tmdb_id=tmdb_id,
                language=language,
                poster_language=poster_language,
                force=True,
            )
            return True, details, update_weekdays, episode_weekdays, row2
        if row.expires_at is not None and row.expires_at > now and row.payload_json:
            payload = _load_json(row.payload_json)
            stored = _load_json(row.update_weekdays_json) if row.update_weekdays_json else None
            update_weekdays = stored if isinstance(stored, list) else []
            episode_weekdays = (
                infer_tv_episode_weekdays_from_details(payload) if isinstance(payload, dict) and media_type == "tv" else []
            )
            return True, payload if isinstance(payload, dict) else None, update_weekdays, episode_weekdays, row
        if row.payload_json:
            trigger_refresh_async(db, media_type=media_type, tmdb_id=tmdb_id, language=language, poster_language=poster_language)
            payload = _load_json(row.payload_json)
            stored = _load_json(row.update_weekdays_json) if row.update_weekdays_json else None
            update_weekdays = stored if isinstance(stored, list) else []
            episode_weekdays = (
                infer_tv_episode_weekdays_from_details(payload) if isinstance(payload, dict) and media_type == "tv" else []
            )
            return True, payload if isinstance(payload, dict) else None, update_weekdays, episode_weekdays, row

    row2, details, update_weekdays, episode_weekdays = refresh_tmdb_detail_sync(
        db,
        media_type=media_type,
        tmdb_id=tmdb_id,
        language=language,
        poster_language=poster_language,
        force=True,
    )
    return True, details, update_weekdays, episode_weekdays, row2


def refresh_linked_tasks(
    db: Session,
    *,
    enabled_only: bool = True,
    max_items: int = 200,
    force: bool = True,
) -> dict[str, int]:
    configured, _, language, poster_language = _get_runtime_tmdb_config(db)
    if not configured:
        return {"configured": 0, "targets": 0, "refreshed": 0}

    stmt = select(Task.tmdb_media_type, Task.tmdb_id).where(Task.tmdb_id.is_not(None))
    if enabled_only:
        stmt = stmt.where(Task.enabled.is_(True))
    pairs = db.execute(stmt).all()

    targets: list[tuple[str, int]] = []
    seen: set[tuple[str, int]] = set()
    for mt, tid in pairs:
        t = str(mt or "").strip().lower()
        if t not in ("movie", "tv"):
            continue
        if tid is None:
            continue
        key = (t, int(tid))
        if key in seen:
            continue
        seen.add(key)
        targets.append(key)

    refreshed = 0
    for t, tid in targets[: max(0, int(max_items))]:
        row, _, _, _ = refresh_tmdb_detail_sync(
            db,
            media_type=t,  # type: ignore[arg-type]
            tmdb_id=tid,
            language=language,
            poster_language=poster_language,
            force=force,
        )
        if row is not None:
            refreshed += 1
    return {"configured": 1, "targets": len(targets), "refreshed": refreshed}


def refresh_expired_cache(
    db: Session,
    *,
    max_items: int = 200,
    force: bool = True,
) -> dict[str, int]:
    configured, _, language, poster_language = _get_runtime_tmdb_config(db)
    if not configured:
        return {"configured": 0, "targets": 0, "refreshed": 0}

    now = _now()
    rows = (
        db.execute(
            select(TMDBMediaCache)
            .where(
                TMDBMediaCache.language == language,
                TMDBMediaCache.poster_language == poster_language,
                or_(TMDBMediaCache.expires_at.is_(None), TMDBMediaCache.expires_at <= now),
            )
            .order_by(TMDBMediaCache.expires_at.asc().nullsfirst())
            .limit(max(1, int(max_items)))
        )
        .scalars()
        .all()
    )

    refreshed = 0
    for row in rows:
        r, _, _, _ = refresh_tmdb_detail_sync(
            db,
            media_type=row.media_type,  # type: ignore[arg-type]
            tmdb_id=int(row.tmdb_id),
            language=language,
            poster_language=poster_language,
            force=force,
        )
        if r is not None:
            refreshed += 1
    return {"configured": 1, "targets": len(rows), "refreshed": refreshed}


def purge_unlinked_cache(db: Session, *criteria) -> int:
    referenced = exists(
        select(1).where(and_(Task.tmdb_id == TMDBMediaCache.tmdb_id, Task.tmdb_media_type == TMDBMediaCache.media_type))
    )
    stmt = delete(TMDBMediaCache).where(~referenced, *criteria)
    res = db.execute(stmt)
    return int(getattr(res, "rowcount", 0) or 0)


def purge_cold_cache(db: Session, *, retention_days: int = 60) -> int:
    cutoff = _now() - timedelta(days=max(1, int(retention_days)))
    return purge_unlinked_cache(
        db,
        TMDBMediaCache.last_accessed_at.is_not(None),
        TMDBMediaCache.last_accessed_at < cutoff,
    )


def list_cache(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    media_type: str | None = None,
    q: str | None = None,
    status: str | None = None,
    expired_only: bool = False,
) -> tuple[bool, int, str, str, list[TMDBMediaCache]]:
    configured, _, language, poster_language = _get_runtime_tmdb_config(db)
    if not configured:
        return False, 0, language, poster_language, []

    p = max(1, int(page))
    ps = max(1, min(200, int(page_size)))
    stmt = select(TMDBMediaCache).where(TMDBMediaCache.language == language, TMDBMediaCache.poster_language == poster_language)

    mt = str(media_type or "").strip().lower()
    if mt in ("movie", "tv"):
        stmt = stmt.where(TMDBMediaCache.media_type == mt)

    s = str(status or "").strip()
    if s:
        stmt = stmt.where(TMDBMediaCache.status == s)

    keyword = str(q or "").strip()
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(or_(TMDBMediaCache.display_title.ilike(like), TMDBMediaCache.original_title.ilike(like)))

    if expired_only:
        now = _now()
        stmt = stmt.where(or_(TMDBMediaCache.expires_at.is_(None), TMDBMediaCache.expires_at <= now))

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0)

    rows = (
        db.execute(stmt.order_by(TMDBMediaCache.expires_at.asc().nullsfirst(), TMDBMediaCache.id.desc()).offset((p - 1) * ps).limit(ps))
        .scalars()
        .all()
    )
    return True, total, language, poster_language, rows


def set_ttl_seconds(db: Session, *, media_type: MediaType, tmdb_id: int, ttl_seconds: int) -> tuple[bool, TMDBMediaCache | None]:
    configured, _, language, poster_language = _get_runtime_tmdb_config(db)
    if not configured:
        return False, None
    row = _get_cache_row(db, media_type=media_type, tmdb_id=tmdb_id, language=language, poster_language=poster_language)
    if row is None:
        return True, None
    now = _now()
    row.expires_at = now + timedelta(seconds=max(60, int(ttl_seconds)))
    db.flush()
    return True, row


def delete_cache_item(db: Session, *, media_type: MediaType, tmdb_id: int) -> tuple[bool, int]:
    configured, _, language, poster_language = _get_runtime_tmdb_config(db)
    if not configured:
        return False, 0
    stmt = delete(TMDBMediaCache).where(
        TMDBMediaCache.media_type == media_type,
        TMDBMediaCache.tmdb_id == tmdb_id,
        TMDBMediaCache.language == language,
        TMDBMediaCache.poster_language == poster_language,
    )
    res = db.execute(stmt)
    return True, int(getattr(res, "rowcount", 0) or 0)
