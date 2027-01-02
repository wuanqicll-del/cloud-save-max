from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.extensions.runtime.adapter_registry import AdapterRegistry
from app.services.drama.filters import timestamp
from app.models.drive_account import DriveAccount
from app.services.resource_search import SearchOutcome, fetch_task_suggestions

if TYPE_CHECKING:
    from app.services.drama.episodes import EpisodePlanner

logger = logging.getLogger(__name__)


def _task_extra(task: Any) -> dict[str, Any]:
    raw = getattr(task, "extra_json", None)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def auto_update_enabled(extra: dict) -> bool:
    # Legacy aggregate tasks defaulted to automatic search; explicit False always wins.
    return bool(extra.get('auto_update_shareurl', extra.get('auto_update_115_shareurl', extra.get('aggregate', False))))


def _pick_aggregate_drive(task: Any) -> str | None:
    drive = getattr(task, "_aggregate_drive", None)
    return drive if drive and drive != '115' and _task_extra(task).get("aggregate") is True else None


def _pick_drive_type(db: Session, task: Any) -> str | None:
    if aggregate_drive := _pick_aggregate_drive(task):
        return aggregate_drive
    account_name = str(getattr(task, "account_name", "") or "").strip()
    if account_name:
        row = db.execute(select(DriveAccount.drive_type).where(DriveAccount.name == account_name)).scalars().first()
        if row:
            dt = str(row or "").strip()
            return dt or None
    detected = AdapterRegistry.detect_drive_type(str(getattr(task, "shareurl", "") or ""))
    return str(detected or "").strip() or None


def is_auto_update_task(db: Session, task: Any) -> bool:
    if str(getattr(task, "task_type", "") or "") != "drama":
        return False
    extra = _task_extra(task)
    if not auto_update_enabled(extra):
        return False
    if extra.get('aggregate') and not _pick_aggregate_drive(task):
        return False
    if not _pick_drive_type(db, task):
        return False
    # 有TMDB时必须是tv类型，没TMDB时也允许自动换链
    tmdb_id = int(getattr(task, "tmdb_id", 0) or 0)
    if tmdb_id > 0:
        if str(getattr(task, "tmdb_media_type", "") or "").strip().lower() != "tv":
            return False
    return True


def preferred_authors(db, task) -> set[str]:
    from app.services.shares.settings import sharer_names

    if _pick_aggregate_drive(task) not in (None, 'quark'):
        return set()
    return sharer_names(db, 'preferred_sharers')


def _search_candidates(db, names, drive, aggregate, addition, outcome):
    options = {key: str(addition.get(key) or '').strip() for key in (
        'search_filter', 'search_exclude', 'search_date_from', 'search_filter_mode', 'search_exclude_mode',
    )}
    by_url = {}
    for keyword in names:
        if not keyword:
            continue
        items, changed, _ = fetch_task_suggestions(db, keyword=keyword, deep=1, drive_type=drive,
                                                   aggregate=aggregate, outcome=outcome, **options)
        if changed:
            # Release the search provider's SQLite write lock before walking remote folders.
            db.commit()
        for item in items or []:
            if not isinstance(item, dict):
                continue
            url = str(item.get('shareurl') or '').strip()
            if url and url not in by_url and AdapterRegistry.detect_drive_type(url) == drive:
                by_url[url] = dict(item, shareurl=url)
    return by_url


def collect_alternatives(db, task, planner: EpisodePlanner, *, progress, addition, preferred, share_cache, log):
    from app.services.resource_search import filter_blocked_sharers
    from app.services.shares.listings import fetch_share_file_list_grouped
    from app.services.shares.validation import validate_share_links_streaming

    batch = getattr(task, '_aggregate_batch', None)
    season, latest = progress.season, progress.episode
    if batch and (goal := batch.state.get('transfer_goal')):
        season, latest = goal['season'], goal['last']
    if planner.covered(season, latest):
        log('已追平或待转存集数均达到最高档，跳过自动搜索')
        return

    drive = _pick_drive_type(db, task)
    names = progress.names or [str(task.taskname or '').strip()]
    log('自动换链：收集其他资源，补齐缺集及更高档位')
    outcome = SearchOutcome()
    candidates = _search_candidates(db, names, drive, bool(batch), addition, outcome)
    if outcome.error:
        if not outcome.responded:
            log(f'自动换链：{outcome.error}')
            return outcome.error
        log('自动换链：部分搜索请求失败，继续使用已返回的资源')
    candidates.pop(str(task.shareurl or '').strip(), None)
    if not candidates:
        log('自动换链：没有其他候选')
        return
    eligible = []
    use_authors = not batch or drive == 'quark'
    for result in validate_share_links_streaming(db, list(candidates), share_cache=share_cache,
                                                 account_name=task.account_name, needs_path=planner.filters.needs_path):
        if not result.ok:
            continue
        item = candidates[result.shareurl]
        author = str(item.get('share_author_name') or result.share_author_name or '').strip()
        item['share_author_name'] = author
        if use_authors and addition.get('preferred_only') and author not in preferred:
            continue
        eligible.append(item)
    if use_authors and not addition.get('show_blocked'):
        eligible = filter_blocked_sharers(db, eligible)
    eligible.sort(key=lambda item: (item['share_author_name'] in preferred, timestamp(item.get('datetime'))), reverse=True)
    logger.info('自动换链：找到%d个候选，当前进度第%d集', len(eligible), planner.current)
    log(f'自动换链：找到 {len(eligible)} 个有效候选')
    for index, item in enumerate(eligible, 1):
        url = item['shareurl']
        groups = fetch_share_file_list_grouped(db, url, account_name=task.account_name,
                                               filters=planner.filters, share_cache=share_cache)
        author = item['share_author_name']
        planner.add(url, groups, preferred=author in preferred, author=author)
        if planner.covered(season, latest):
            log(f'已检查 {index} 个候选，待转存集数均达到最高档，停止继续遍历')
            break
