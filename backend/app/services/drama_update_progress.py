from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.models.task_savepath_snapshot import TaskSavepathSnapshot
from app.schemas.task import DramaUpdateProgressOut

logger = logging.getLogger(__name__)


_SH_TZ = ZoneInfo("Asia/Shanghai")


def _parse_air_date(value: Any) -> date | None:
    try:
        s = str(value or "").strip()
        if not s:
            return None
        return date.fromisoformat(s)
    except Exception:
        return None


def resolve_tmdb_latest_aired_episode(details: dict[str, Any] | None) -> tuple[int | None, int | None, str | None]:
    if not isinstance(details, dict):
        return None, None, "TMDB 缓存缺失"

    today = datetime.now(_SH_TZ).date()
    latest = (0, 0)

    def consider(item, parent=None, *, confirmed=False):
        nonlocal latest
        if not isinstance(item, dict):
            return
        # A date-only schedule cannot confirm today's release. TMDB's last episode can.
        aired = _parse_air_date(item.get('air_date'))
        if (aired and aired > today) or (not confirmed and (not aired or aired == today)):
            return
        try:
            season = int(item.get('season_number', parent))
            episode = int(item.get('episode_number'))
        except (TypeError, ValueError):
            return
        if season > 0 and episode > 0:
            latest = max(latest, (season, episode))

    consider(details.get('last_episode_to_air'), confirmed=True)
    consider(details.get('next_episode_to_air'))
    seasons = details.get('seasons_full')
    for season in seasons if isinstance(seasons, list) else ():
        if not isinstance(season, dict) or not isinstance(season.get('episodes'), list):
            continue
        for episode in season['episodes']:
            consider(episode, season.get('season_number'))
    if not latest[0]:
        return None, None, 'TMDB 暂无已确认播出的集数'
    return latest[0], latest[1], None


def resolve_saved_latest_episode_from_snapshot(
    *,
    snapshot: TaskSavepathSnapshot,
    tmdb_season: int,
) -> tuple[int | None, int | None, str | None]:
    try:
        saved_season = int(getattr(snapshot, "saved_latest_season", None) or 0)
    except Exception:
        saved_season = 0
    try:
        saved_episode = int(getattr(snapshot, "saved_latest_episode", None) or 0)
    except Exception:
        saved_episode = 0

    if saved_season <= 0 or saved_episode <= 0:
        return None, None, "快照未记录已存最新集数"
    if int(saved_season) != int(tmdb_season):
        return None, None, "当前季无匹配文件"
    return int(saved_season), int(saved_episode), None


def build_drama_update_progress(
    *,
    tmdb_details: dict[str, Any] | None,
    snapshot: TaskSavepathSnapshot | None,
) -> DramaUpdateProgressOut:
    tmdb_season, tmdb_episode, tmdb_reason = resolve_tmdb_latest_aired_episode(tmdb_details)

    if snapshot is None:
        return DramaUpdateProgressOut(available=False, tmdb_season=tmdb_season, tmdb_episode=tmdb_episode, reason="无快照")

    # 没有TMDB时，只返回已保存的进度
    if tmdb_season is None or tmdb_episode is None:
        saved_season = getattr(snapshot, "saved_latest_season", None)
        saved_episode = getattr(snapshot, "saved_latest_episode", None)
        return DramaUpdateProgressOut(
            available=bool(saved_season is not None and saved_episode is not None),
            saved_season=saved_season,
            saved_episode=saved_episode,
            snapshot_captured_at=snapshot.captured_at if snapshot is not None else None,
            reason=tmdb_reason or "无TMDB信息",
        )

    saved_season, saved_episode, saved_reason = resolve_saved_latest_episode_from_snapshot(
        snapshot=snapshot,
        tmdb_season=int(tmdb_season),
    )

    if saved_season is None or saved_episode is None:
        return DramaUpdateProgressOut(
            available=False,
            tmdb_season=tmdb_season,
            tmdb_episode=tmdb_episode,
            saved_season=saved_season,
            saved_episode=saved_episode,
            snapshot_captured_at=snapshot.captured_at,
            reason=saved_reason or "快照解析失败",
        )

    behind = max(0, int(tmdb_episode) - int(saved_episode))
    is_latest = behind == 0
    return DramaUpdateProgressOut(
        available=True,
        tmdb_season=tmdb_season,
        tmdb_episode=tmdb_episode,
        saved_season=saved_season,
        saved_episode=saved_episode,
        behind_episodes=behind,
        is_latest=is_latest,
        snapshot_captured_at=snapshot.captured_at,
        reason=saved_reason,
    )
