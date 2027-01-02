import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select, update as sa_update
from sqlalchemy.orm import Session

from app.models.task import Task
from app.models.tmdb_media_cache import TMDBMediaCache
from app.services.tmdb.images import tmdb_image_path
from app.services.tmdb.settings import get_or_create_tmdb_setting, get_tmdb_runtime_config


def tmdb_lang_pair(db: Session) -> tuple[str, str]:
    cfg = get_tmdb_runtime_config(get_or_create_tmdb_setting(db))
    language = str(cfg.get("language") or "zh-CN").strip() or "zh-CN"
    poster_language = str(cfg.get("poster_language") or "zh-CN").strip() or "zh-CN"
    return language, poster_language


def tmdb_cache_key(item) -> tuple[str, int] | None:
    tmdb_id = getattr(item, "tmdb_id", None)
    if tmdb_id is None:
        return None
    try:
        tid = int(tmdb_id)
    except Exception:
        return None
    if tid <= 0:
        return None
    mt = str(getattr(item, "tmdb_media_type", None) or "").strip().lower()
    if mt not in ("movie", "tv"):
        return None
    return mt, tid


def load_tmdb_maps(db: Session, items: list[object], *, payload_only: bool = False):
    ids: dict[str, set[int]] = {"tv": set(), "movie": set()}
    payload_ids: set[int] = set()
    for item in items:
        key = tmdb_cache_key(item)
        if key is None:
            continue
        mt, tid = key
        if mt == "tv" and getattr(item, "task_type", None) == "drama":
            payload_ids.add(tid)
        elif payload_only:
            continue
        ids[mt].add(tid)

    conds = [and_(TMDBMediaCache.media_type == mt, TMDBMediaCache.tmdb_id.in_(values))
             for mt, values in ids.items() if values]
    if not conds:
        return {}, {}, {}

    language, poster_language = tmdb_lang_pair(db)
    rows = db.execute(
        select(TMDBMediaCache.media_type, TMDBMediaCache.tmdb_id, TMDBMediaCache.status,
               TMDBMediaCache.poster_path, TMDBMediaCache.payload_json)
        .where(TMDBMediaCache.language == language, TMDBMediaCache.poster_language == poster_language, or_(*conds))
        .order_by(TMDBMediaCache.updated_at.desc())
        .execution_options(yield_per=20)
    )
    statuses: dict[tuple[str, int], str | None] = {}
    payloads: dict[tuple[str, int], dict[str, object] | None] = {}
    images: dict[tuple[str, int], tuple[str | None, str | None]] = {}
    for mt, tid, status, poster, raw in rows:
        key = (str(mt or "").strip().lower(), int(tid))
        if key in statuses:
            continue
        statuses[key] = str(status or "").strip() or None
        details = parse_tmdb_payload(raw)
        if key[0] == "tv" and key[1] in payload_ids:
            payloads[key] = details
        if not payload_only:
            # Only the poster has a summary column. Keep full details for drama progress only.
            images[key] = (
                tmdb_image_path(poster) or tmdb_image_path((details or {}).get("poster_path")),
                tmdb_image_path((details or {}).get("backdrop_path")),
            )
    return statuses, payloads, images


def parse_tmdb_payload(payload: str | None) -> dict[str, object] | None:
    try:
        parsed = json.loads(payload) if payload else None
    except (TypeError, ValueError, RecursionError):
        return None
    return parsed if isinstance(parsed, dict) else None


def tmdb_ended(status: str | None, details: dict[str, object] | None) -> bool:
    if not status:
        return False
    if status in ("Ended", "Canceled"):
        return True
    # Missing scheduling data must not cause a bulk stop.
    if not details or "next_episode_to_air" not in details or details["next_episode_to_air"] is not None:
        return False
    last = details.get("last_episode_to_air")
    seasons = details.get("seasons")
    if not isinstance(last, dict) or last.get("episode_type") != "finale" or not isinstance(seasons, list):
        return False
    latest = max(
        (s["season_number"] for s in seasons if isinstance(s, dict) and type(s.get("season_number")) is int),
        default=0,
    )
    if latest <= 0 or last.get("season_number") != latest:
        return False
    try:
        aired = date.fromisoformat(str(last.get("air_date")))
    except ValueError:
        return False
    return aired <= datetime.now(ZoneInfo("Asia/Shanghai")).date()


def load_tmdb_payload_map(db: Session, items: list[object]) -> dict[tuple[str, int], dict[str, object] | None]:
    return load_tmdb_maps(db, items, payload_only=True)[1]


def stop_completed_tasks(db: Session) -> tuple[int, list[int]]:
    language, poster_language = tmdb_lang_pair(db)

    checked = (
        db.execute(
            select(func.count(Task.id)).where(
                Task.task_type == "drama",
                Task.enabled.is_(True),
                Task.tmdb_id.is_not(None),
                Task.tmdb_media_type == "tv",
            )
        )
        .scalar_one()
    )
    candidates = db.execute(
        select(Task.id, TMDBMediaCache.status, TMDBMediaCache.payload_json)
        .join(
            TMDBMediaCache,
            and_(
                TMDBMediaCache.media_type == Task.tmdb_media_type,
                TMDBMediaCache.tmdb_id == Task.tmdb_id,
                TMDBMediaCache.language == language,
                TMDBMediaCache.poster_language == poster_language,
            ),
        )
        .where(
            Task.task_type == "drama",
            Task.enabled.is_(True),
            Task.tmdb_id.is_not(None),
            Task.tmdb_media_type == "tv",
        )
        .order_by(Task.id.desc())
        .execution_options(yield_per=20)
    )
    matched_ids = [
        task_id for task_id, status, payload in candidates
        if tmdb_ended((status or "").strip(), parse_tmdb_payload(payload))
    ]


    if matched_ids:
        db.execute(sa_update(Task).where(Task.id.in_(matched_ids)).values(enabled=False))
    return checked, matched_ids
