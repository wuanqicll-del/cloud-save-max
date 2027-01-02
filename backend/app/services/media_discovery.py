from __future__ import annotations

from typing import Any, Literal

from sqlalchemy.orm import Session

from app.services.tmdb.cache import get_tmdb_detail_cached
from app.services.tmdb.settings import get_or_create_tmdb_setting, get_tmdb_runtime_config
from app.thirdparty.douban_client import DoubanClient
from app.thirdparty.tmdb_client import TMDBClient


_douban_client = DoubanClient()


MediaType = Literal["movie", "tv"]


def list_douban_categories() -> list[dict[str, Any]]:
    raw = _douban_client.get_categories()
    out: list[dict[str, Any]] = []
    for key, item in raw.items():
        out.append(
            {
                "key": key,
                "label": item.get("label"),
                "media_type": item.get("media_type"),
                "subs": [{"key": x, "label": x} for x in (item.get("subs") or [])],
            }
        )
    return out


def fetch_douban_list(*, main_category: str, sub_category: str, start: int = 0, limit: int = 20) -> dict[str, Any]:
    return _douban_client.get_list_data(main_category, sub_category, start=start, limit=limit)


def _to_tmdb_brief(item: dict[str, Any], *, media_type: MediaType) -> dict[str, Any]:
    if media_type == "movie":
        return {
            "id": item.get("id"),
            "media_type": "movie",
            "title": item.get("title"),
            "original_title": item.get("original_title"),
            "overview": item.get("overview"),
            "poster_path": item.get("poster_path"),
            "vote_average": item.get("vote_average"),
            "release_date": item.get("release_date"),
        }
    return {
        "id": item.get("id"),
        "media_type": "tv",
        "name": item.get("name"),
        "original_name": item.get("original_name"),
        "overview": item.get("overview"),
        "poster_path": item.get("poster_path"),
        "vote_average": item.get("vote_average"),
        "first_air_date": item.get("first_air_date"),
    }


def tmdb_search(
    db: Session, *, q: str, search_type: str = "multi", page: int = 1, year: str | None = None
) -> tuple[bool, list[dict[str, Any]], int, int, int]:
    setting = get_or_create_tmdb_setting(db)
    cfg = get_tmdb_runtime_config(setting)
    api_key = str(cfg.get("api_key") or "").strip()
    if not api_key:
        return False, [], 1, 0, 0
    language = str(cfg.get("language") or "zh-CN")
    client = TMDBClient(api_key, language=language)

    st = str(search_type or "multi").strip().lower()
    if st == "movie":
        raw = client.search_movie_page(q, year=year, page=page)
        results = list(raw.get("results") or [])
        out = [_to_tmdb_brief(x, media_type="movie") for x in results]
        return True, out, int(raw.get("page") or page), int(raw.get("total_pages") or 0), int(raw.get("total_results") or 0)
    if st == "tv":
        raw = client.search_tv_page(q, year=year, page=page)
        results = list(raw.get("results") or [])
        out = [_to_tmdb_brief(x, media_type="tv") for x in results]
        return True, out, int(raw.get("page") or page), int(raw.get("total_pages") or 0), int(raw.get("total_results") or 0)

    raw = client.search_multi_page(q, page=page)
    results = list(raw.get("results") or [])
    out: list[dict[str, Any]] = []
    for item in results:
        t = str(item.get("media_type") or "").strip()
        if t not in ("movie", "tv"):
            continue
        out.append(_to_tmdb_brief(item, media_type=t))  # type: ignore[arg-type]
    return True, out, int(raw.get("page") or page), int(raw.get("total_pages") or 0), int(raw.get("total_results") or 0)


def tmdb_detail(
    db: Session,
    *,
    media_type: MediaType,
    tmdb_id: int,
) -> tuple[bool, dict[str, Any] | None, list[int], list[int]]:
    configured, data, update_weekdays, episode_weekdays, _row = get_tmdb_detail_cached(db, media_type=media_type, tmdb_id=tmdb_id)
    return configured, data, update_weekdays, episode_weekdays
