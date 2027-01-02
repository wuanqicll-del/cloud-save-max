from __future__ import annotations

import json
import logging
from dataclasses import dataclass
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

    now = datetime.now(_SH_TZ)
    today = now.date()
    latest = (0, 0)

    def consider(item, parent):
        nonlocal latest
        if not isinstance(item, dict):
            return
        # TMDB schedules have dates only; use 17:00 Shanghai time as the release cutoff.
        aired = _parse_air_date(item.get('air_date'))
        if not aired or aired > today or (aired == today and now.hour < 17):
            return
        try:
            season = int(item.get('season_number', parent))
            episode = int(item.get('episode_number'))
        except (TypeError, ValueError):
            return
        if season > 0 and episode > 0:
            latest = max(latest, (season, episode))

    seasons = details.get('seasons_full')
    for season in seasons if isinstance(seasons, list) else ():
        if not isinstance(season, dict) or not isinstance(season.get('episodes'), list):
            continue
        for episode in season['episodes']:
            consider(episode, season.get('season_number'))
    if not latest[0]:
        return None, None, 'TMDB 暂无符合播出时间的集数'
    return latest[0], latest[1], None


@dataclass(frozen=True, slots=True)
class AiredProgress:
    """Hold one local schedule decision through the run, including background upload verification."""
    tmdb_id: int | None = None
    season: int | None = None
    episode: int | None = None
    names: tuple[str, ...] = ()

    def reached(self, season, episode) -> bool:
        return bool(self.season and self.episode and season and episode
                    and (season, episode) >= (self.season, self.episode))


def load_aired_progress(db, task, *, cached=None) -> AiredProgress:
    tid = getattr(task, 'tmdb_id', None)
    if not tid or tid <= 0 or task.tmdb_media_type != 'tv':
        return AiredProgress()
    if cached is None:
        from app.services.drama.tmdb_status import load_tmdb_payload_map

        try:
            cached = load_tmdb_payload_map(db, [task])
        except Exception:
            logger.warning('无法读取本地排期，跳过已播进度判断 tmdb_id=%s', tid, exc_info=True)
            return AiredProgress(tid)
    detail = cached.get(('tv', tid))
    if not detail:
        return AiredProgress(tid)
    season, episode, _ = resolve_tmdb_latest_aired_episode(detail)
    names = (str(detail.get(key) or '').strip() for key in ('name', 'original_name'))
    return AiredProgress(tid, season, episode, tuple(dict.fromkeys(n for n in names if n)))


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


def update_file_min_date(db, task, snapshot_row, emit_line, progress, source_day: str | None) -> str | None:
    # None means the latest saved episode was not part of this transfer.
    if source_day is None or not snapshot_row or not progress or not progress.episode:
        return
    if task.tmdb_media_type != 'tv' or task.tmdb_id != progress.tmdb_id:
        return
    try:
        addition = json.loads(task.addition_json or '{}')
        if str(addition.get('auto_update_file_min_date') or '').strip() != '1':
            return
        if not progress.reached(snapshot_row.saved_latest_season, snapshot_row.saved_latest_episode):
            return
        if not source_day:
            episode = f'S{snapshot_row.saved_latest_season:02d}E{snapshot_row.saved_latest_episode:02d}'
            warning = f'⚠️《{task.taskname}》{episode} 分享源文件修改时间缺失或无效，未更新文件时间过滤。'
            emit_line(warning)
            return warning
        old_date = str(addition.get('file_min_date') or '').strip()
        if source_day != old_date:
            addition['file_min_date'] = source_day
            task.addition_json = json.dumps(addition, ensure_ascii=False)
            db.commit()
            emit_line(f"自动更新文件时间过滤: {old_date or '(无)'} -> {source_day}（分享源文件）")
    except Exception:
        pass
