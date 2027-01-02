from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Literal

from app.thirdparty.tmdb_client import TMDBClient


MediaType = Literal["movie", "tv"]


def _pick_date(value: Any) -> str | None:
    v = str(value or "").strip()
    return v or None


def _pick_year(value: Any) -> str | None:
    d = _pick_date(value)
    if not d or len(d) < 4:
        return None
    y = d[:4]
    return y if y.isdigit() else None


def _parse_date(value: Any) -> date | None:
    try:
        ds = str(value or "").strip()
        if not ds:
            return None
        return date.fromisoformat(ds)
    except Exception:
        return None


def compute_expires_at(details: dict[str, Any], *, media_type: MediaType, now: datetime, fail_count: int = 0) -> datetime:
    if fail_count > 0:
        hours = min((2 ** max(0, fail_count - 1)), 24)
        return now + timedelta(hours=int(hours))

    if media_type == "movie":
        rd = _parse_date(details.get("release_date"))
        if rd is not None:
            if abs((rd - now.date()).days) <= 90:
                return now + timedelta(days=7)
        return now + timedelta(days=30)

    status = str(details.get("status") or "").strip()
    if status in ("Returning Series", "In Production"):
        next_ep = details.get("next_episode_to_air") if isinstance(details.get("next_episode_to_air"), dict) else None
        next_day = _parse_date(next_ep.get("air_date") if isinstance(next_ep, dict) else None)
        if next_day is not None and 0 <= (next_day - now.date()).days <= 14:
            return now + timedelta(hours=6)
        return now + timedelta(hours=12)
    if status in ("Ended", "Canceled"):
        return now + timedelta(days=30)
    return now + timedelta(hours=24)


def _infer_weekdays_from_weekday_samples(weekdays: list[int]) -> list[int]:
    samples = [int(x) for x in weekdays if 1 <= int(x) <= 7]
    if not samples:
        return []
    unique = sorted({int(x) for x in samples if 1 <= int(x) <= 7})
    total = len(samples)
    decay = 0.9
    raw_counts: dict[int, int] = {}
    weighted_counts: dict[int, float] = {}
    weighted_total = 0.0
    for i, day in enumerate(samples):
        age = (total - 1) - i
        w = float(decay**age)
        weighted_total += w
        raw_counts[int(day)] = int(raw_counts.get(int(day), 0)) + 1
        weighted_counts[int(day)] = float(weighted_counts.get(int(day), 0.0)) + w

    most_day, most_weight = max(weighted_counts.items(), key=lambda x: x[1])
    picked: list[int] = []
    if total >= 4 and weighted_total > 0 and (most_weight / weighted_total) >= 0.6:
        picked = [int(most_day)]
    else:
        for d, w in sorted(weighted_counts.items(), key=lambda x: x[1], reverse=True):
            if int(raw_counts.get(int(d), 0)) >= 2 and weighted_total > 0 and (w / weighted_total) >= 0.2:
                picked.append(int(d))
        if not picked:
            picked = list({int(x) for x in samples})

    picked = sorted({int(x) for x in picked if 1 <= int(x) <= 7})
    if total >= 7 and len(unique) >= 5 and weighted_total > 0 and (most_weight / weighted_total) <= 0.4:
        return unique
    return picked[:3]


def infer_tv_episode_weekdays_from_details(details: dict[str, Any]) -> list[int]:
    def compute(*, season_number: int | None) -> list[int]:
        out: list[date] = []
        seen: set[date] = set()

        seasons_full = details.get("seasons_full") if isinstance(details.get("seasons_full"), list) else []
        for s in seasons_full:
            if not isinstance(s, dict):
                continue
            try:
                sn = int(s.get("season_number") or 0)
            except Exception:
                sn = 0
            if sn <= 0:
                continue
            if season_number is not None and sn != int(season_number):
                continue
            episodes = s.get("episodes") if isinstance(s.get("episodes"), list) else []
            for ep in episodes:
                if not isinstance(ep, dict):
                    continue
                dt = _parse_date(ep.get("air_date"))
                if dt is None or dt in seen:
                    continue
                seen.add(dt)
                out.append(dt)

        last_ep = details.get("last_episode_to_air") if isinstance(details.get("last_episode_to_air"), dict) else None
        last_dt = _parse_date(last_ep.get("air_date") if isinstance(last_ep, dict) else None)
        if last_dt is not None and last_dt not in seen:
            seen.add(last_dt)
            out.append(last_dt)

        next_ep = details.get("next_episode_to_air") if isinstance(details.get("next_episode_to_air"), dict) else None
        next_dt = _parse_date(next_ep.get("air_date") if isinstance(next_ep, dict) else None)
        if next_dt is not None and next_dt not in seen:
            seen.add(next_dt)
            out.append(next_dt)

        out.sort()
        if not out:
            return []
        if len(out) > 100:
            out = out[-100:]
        weekdays = [d.isoweekday() for d in out]
        return _infer_weekdays_from_weekday_samples(weekdays)

    last_ep = details.get("last_episode_to_air") if isinstance(details.get("last_episode_to_air"), dict) else None
    last_season_number = int(last_ep.get("season_number") or 0) if isinstance(last_ep, dict) else 0
    if last_season_number > 0:
        picked = compute(season_number=last_season_number)
        if picked:
            return picked
    return compute(season_number=None)


def infer_tv_update_weekdays(tv_id: int, details: dict[str, Any], client: TMDBClient) -> list[int]:
    def parse_weekday(value: Any) -> int | None:
        dt = _parse_date(value)
        return dt.isoweekday() if dt is not None else None

    next_ep = details.get("next_episode_to_air") if isinstance(details.get("next_episode_to_air"), dict) else None
    next_day = parse_weekday(next_ep.get("air_date") if isinstance(next_ep, dict) else None)

    last_ep = details.get("last_episode_to_air") if isinstance(details.get("last_episode_to_air"), dict) else None
    season_number = int(last_ep.get("season_number") or 0) if isinstance(last_ep, dict) else 0
    if season_number <= 0:
        seasons = details.get("seasons") if isinstance(details.get("seasons"), list) else []
        best = 0
        for s in seasons:
            if not isinstance(s, dict):
                continue
            try:
                n = int(s.get("season_number") or 0)
            except Exception:
                continue
            if n > best:
                best = n
        season_number = best

    weekdays: list[int] = []
    if season_number > 0:
        picked = None
        seasons_full = details.get("seasons_full") if isinstance(details.get("seasons_full"), list) else []
        for s in seasons_full:
            if not isinstance(s, dict):
                continue
            try:
                sn = int(s.get("season_number") or 0)
            except Exception:
                continue
            if sn == int(season_number):
                picked = s
                break

        season = picked if isinstance(picked, dict) else (client.get_tv_season(tv_id, season_number) or {})
        episodes = season.get("episodes") if isinstance(season.get("episodes"), list) else []
        air_dates: list[str] = []
        for ep in episodes:
            if not isinstance(ep, dict):
                continue
            ad = str(ep.get("air_date") or "").strip()
            if ad:
                air_dates.append(ad)
        air_dates.sort()
        for ad in air_dates[-10:]:
            d = parse_weekday(ad)
            if d is not None:
                weekdays.append(d)

    if next_day is not None:
        weekdays.append(next_day)

    return _infer_weekdays_from_weekday_samples(weekdays)


def extract_summary(details: dict[str, Any], *, media_type: MediaType) -> dict[str, Any]:
    if media_type == "movie":
        title = str(details.get("title") or "").strip() or None
        original = str(details.get("original_title") or "").strip() or None
        release_date = _pick_date(details.get("release_date"))
        return {
            "display_title": title,
            "original_title": original,
            "year": _pick_year(release_date),
            "status": str(details.get("status") or "").strip() or None,
            "release_date": release_date,
            "poster_path": _pick_date(details.get("poster_path")),
            "vote_average": details.get("vote_average"),
            "vote_count": details.get("vote_count"),
        }

    name = str(details.get("name") or "").strip() or None
    original_name = str(details.get("original_name") or "").strip() or None
    first_air_date = _pick_date(details.get("first_air_date"))
    last_air_date = _pick_date(details.get("last_air_date"))
    next_ep = details.get("next_episode_to_air") if isinstance(details.get("next_episode_to_air"), dict) else None
    next_episode_air_date = _pick_date(next_ep.get("air_date") if isinstance(next_ep, dict) else None)
    return {
        "display_title": name,
        "original_title": original_name,
        "year": _pick_year(first_air_date),
        "status": str(details.get("status") or "").strip() or None,
        "first_air_date": first_air_date,
        "last_air_date": last_air_date,
        "next_episode_air_date": next_episode_air_date,
        "poster_path": _pick_date(details.get("poster_path")),
        "vote_average": details.get("vote_average"),
        "vote_count": details.get("vote_count"),
    }


def fetch_tmdb_detail(
    client: TMDBClient,
    *,
    media_type: MediaType,
    tmdb_id: int,
    language: str,
    poster_language: str,
) -> tuple[dict[str, Any] | None, list[int], list[int]]:
    if media_type == "movie":
        details = client.get_movie_details(tmdb_id)
    else:
        details = client.get_tv_details(tmdb_id)
    if not details:
        return None, [], []

    if poster_language == "original":
        original_language = str(details.get("original_language") or "")
        if original_language == "zh":
            original_language = "zh-CN"
        if original_language and original_language != language:
            if media_type == "movie":
                alt = client.get_movie_details(tmdb_id, language=original_language)
            else:
                alt = client.get_tv_details(tmdb_id, language=original_language)
            if alt and alt.get("poster_path"):
                details["poster_path"] = alt.get("poster_path")

    update_weekdays: list[int] = []
    episode_weekdays: list[int] = []
    if media_type == "tv":
        seasons = details.get("seasons") if isinstance(details.get("seasons"), list) else []
        season_numbers: list[int] = []
        for s in seasons:
            if not isinstance(s, dict):
                continue
            try:
                sn = int(s.get("season_number"))
            except Exception:
                continue
            if sn >= 0:
                season_numbers.append(sn)
        season_numbers = sorted({int(x) for x in season_numbers})

        seasons_full: list[dict[str, Any]] = []
        failed: list[int] = []
        for sn in season_numbers:
            season = client.get_tv_season(tmdb_id, int(sn))
            if isinstance(season, dict) and season:
                seasons_full.append(season)
            else:
                failed.append(int(sn))
        if seasons_full:
            details["seasons_full"] = seasons_full
            details["seasons_full_meta"] = {"expected": len(season_numbers), "fetched": len(seasons_full), "failed": failed[:50]}
        update_weekdays = infer_tv_update_weekdays(tmdb_id, details, client)
        episode_weekdays = infer_tv_episode_weekdays_from_details(details)
    return details, update_weekdays, episode_weekdays
