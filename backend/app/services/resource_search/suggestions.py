from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Any

from cachetools import TTLCache
from sqlalchemy.orm import Session

from app.services.shares.settings import preview_cache_ttl
from .sources import ensure_default_sources, load_config, pansou_recheck_delay, store_refreshed_token
from .filters import filter_suggestions, normalize_drive_type
from .providers import CloudSaverClient, PanSouClient, pansou_cloud_type


# Only the source batches are shared. Filtering and validation mutate per-request copies.
_search_cache_ttl = 300
_search_cache = TTLCache(maxsize=500, ttl=_search_cache_ttl)
_search_cache_lock = threading.Condition()
_search_flights = {}
_source_generation = 0


@dataclass
class SearchOutcome:
    """Accumulate provider health across aliases without parsing filter messages."""
    responded: bool = False
    error: str | None = None


class _SearchFlight:
    def __init__(self, cancelled):
        self.clients = [cancelled]
        self.batches = []
        self.failed = False
        self.done = False

    def is_set(self):
        with _search_cache_lock:
            return all(event is not None and event.is_set() for event in self.clients)

    def wait(self, seconds):
        # A disconnected UI must not cancel the recheck for a waiting task.
        end = time.monotonic() + seconds
        while (remaining := end - time.monotonic()) > 0:
            with _search_cache_lock:
                for event in self.clients:
                    if event is None or not event.is_set():
                        break
                else:
                    return True
            if event is None:
                time.sleep(remaining)
                break
            event.wait(remaining)
        return self.is_set()

    def follow(self, cancelled, deliver):
        index = 0
        while not (cancelled and cancelled.is_set()):
            with _search_cache_lock:
                if index == len(self.batches):
                    if self.done:
                        return
                    _search_cache_lock.wait(timeout=0.5 if cancelled else None)
                    continue
                items = self.batches[index]
                index += 1
            deliver(items)


def _update_search_cache_ttl() -> None:
    global _search_cache, _search_cache_ttl
    ttl = preview_cache_ttl()
    with _search_cache_lock:
        if ttl != _search_cache_ttl:
            _search_cache_ttl = ttl
            _search_cache = TTLCache(maxsize=500, ttl=ttl)
            _search_flights.clear()


def cache_clear() -> None:
    global _source_generation
    with _search_cache_lock:
        _source_generation += 1
        _search_cache.clear()
        _search_flights.clear()


def fetch_task_suggestions(
    db: Session,
    keyword: str,
    deep: int,
    *,
    filter_invalid: bool = True,
    drive_type: str | None = None,
    aggregate: bool = False,
    search_filter: str = "",
    search_exclude: str = "",
    search_date_from: str = "",
    search_filter_mode: str = "",
    search_exclude_mode: str = "",
    on_batch: Callable[[list[dict[str, Any]], str | None, dict[str, int]], None] | None = None,
    cancelled: threading.Event | None = None,
    stats: dict[str, int] | None = None,
    outcome: SearchOutcome | None = None,
) -> tuple[list[dict[str, Any]], bool, str | None]:
    keyword = str(keyword or "").strip()
    if len(keyword) < 2:
        return ([], False, None)
    deep = deep or 0
    dt_filter = normalize_drive_type(drive_type)
    if dt_filter == '__aggregate_drama__' or (aggregate and (dt_filter == '115' or not pansou_cloud_type(dt_filter))):
        if outcome is not None:
            outcome.error = '请先选择资源账号'
        return ([], False, '请先选择资源账号')
    filter_keywords = [kw.strip().lower() for kw in str(search_filter or "").split("|") if kw.strip()]
    exclude_keywords = [kw.strip().lower() for kw in str(search_exclude or "").split("|") if kw.strip()]
    date_from = str(search_date_from or "").strip()
    filter_mode = str(search_filter_mode or "all").strip().lower()  # all / any
    exclude_mode = str(search_exclude_mode or "any").strip().lower()  # all / any

    with _search_cache_lock:
        generation = _source_generation
    rows = ensure_default_sources(db)
    cfg_ps = load_config(rows["pansou"].config_json or "")
    recheck_delay = pansou_recheck_delay(cfg_ps)
    original_cs = rows["cloudsaver"].config_json
    cfg_cs = load_config(original_cs or "")
    cs_enabled = bool(rows['cloudsaver'].enabled)
    server = str(cfg_ps.get('server') or '').strip() if rows['pansou'].enabled else ''
    if not cs_enabled and not rows['pansou'].enabled:
        if outcome is not None:
            outcome.error = '请先启用搜索源'
        return [], False, '请先启用搜索源'
    cache_key = (keyword.lower(), deep, dt_filter, recheck_delay, server, cs_enabled,
                 cfg_cs.get('server') if cs_enabled else None, cfg_cs.get('username') if cs_enabled else None)

    def cs_search():
        try:
            server = str(cfg_cs.get("server") or "").strip()
            username = str(cfg_cs.get("username") or "").strip()
            password = str(cfg_cs.get("password") or "")
            token = str(cfg_cs.get("token") or "")
            if not (server and username and password):
                return None
            cs = CloudSaverClient(server)
            cs.set_auth(username=username, password=password, token=token)
            search = cs.auto_login_search(keyword.lower())
            if not search.get("success"):
                return None
            new_token = search.get("new_token") or None
            results = cs.clean_search_results(search.get("data"), keyword=keyword.lower())
            return (results, new_token)
        except Exception:
            return None

    def filter_batch(items: list[dict[str, Any]], counts: dict[str, int] | None) -> tuple[list[dict[str, Any]], str | None]:
        return filter_suggestions(
            db, items, keyword=keyword, dt_filter=dt_filter,
            filter_invalid=filter_invalid, filter_keywords=filter_keywords, exclude_keywords=exclude_keywords,
            filter_mode=filter_mode, exclude_mode=exclude_mode, date_from=date_from, stats=counts,
        )

    search_results: list[dict[str, Any]] = []
    new_token: str | None = None
    seen: set[str] = set()
    messages: list[str] = []

    def deliver(batch):
        if cancelled and cancelled.is_set():
            return
        items = [dict(x) for x in batch]
        if not on_batch:
            search_results.extend(items)
            return
        fresh = [x for x in items if str(x.get('shareurl') or '').strip() not in seen]
        seen.update(str(x.get('shareurl') or '').strip() for x in fresh)
        counts = {'total': 0}
        filtered, msg = filter_batch(fresh, counts) if fresh else ([], None)
        search_results.extend(filtered)
        if msg and msg not in messages:
            messages.append(msg)
        on_batch(filtered, msg, counts)

    _update_search_cache_ttl()
    with _search_cache_lock:
        # A save between reading the sources and joining a flight isolates this request.
        if generation != _source_generation:
            cached, leader, flight = None, True, _SearchFlight(cancelled)
        elif (cached := _search_cache.get(cache_key)) is None:
            flight = _search_flights.get(cache_key)
            leader = flight is None or flight.is_set()
            if leader:
                flight = _search_flights[cache_key] = _SearchFlight(cancelled)
            else:
                flight.clients.append(cancelled)

    if cached is not None:
        for batch in cached:
            deliver(batch)
    elif not leader:
        flight.follow(cancelled, deliver)
    else:
        complete = False
        try:
            flight.failed = bool(rows['pansou'].enabled and not server)
            with ThreadPoolExecutor(max_workers=2) as executor:
                cs_future = executor.submit(cs_search) if cs_enabled else None
                pending = {cs_future} if cs_future else set()
                pansou = PanSouClient(server) if server else None
                if pansou:
                    batches = pansou.search_batches(
                        keyword.lower(), refresh=deep == 1, drive_type=dt_filter,
                        aggregate=aggregate, recheck_delay_seconds=recheck_delay, cancelled=flight,
                    )
                    first = executor.submit(next, batches, None)
                    pending.add(first)
                while pending and not flight.is_set():
                    done, pending = wait(pending, return_when=FIRST_COMPLETED)
                    for fut in done:
                        if fut.exception() is not None or fut.result() is None:
                            flight.failed = True
                            continue
                        if fut is cs_future:
                            items, new_token = fut.result()
                        else:
                            items = fut.result()
                            if fut is first and recheck_delay:
                                pending.add(executor.submit(next, batches, None))
                        items = [x for x in items if isinstance(x, dict)]
                        with _search_cache_lock:
                            flight.batches.append(items)
                            _search_cache_lock.notify_all()
                        deliver(items)
            complete = not flight.failed and not flight.is_set() and not (pansou and pansou.has_pending_sources)
        finally:
            with _search_cache_lock:
                if _search_flights.get(cache_key) is flight:
                    del _search_flights[cache_key]
                    if complete:
                        _search_cache[cache_key] = tuple(flight.batches)
                flight.done = True
                _search_cache_lock.notify_all()

    if outcome is not None and (cached is not None or flight.batches):
        outcome.responded = True
    warning = None
    if cached is None and flight.failed and not (cancelled and cancelled.is_set()):
        if outcome is not None:
            outcome.error = '搜索源请求失败，请稍后重试'
        if not flight.batches:
            if on_batch or stats is not None:
                raise RuntimeError('搜索源请求失败')
            return [], False, '搜索源请求失败，请稍后重试'
        warning = '部分搜索请求失败，结果可能不完整'
        if on_batch:
            on_batch([], warning, {'total': 0})
    token_saved = bool(new_token) and store_refreshed_token(db, original_cs, new_token)
    if on_batch:
        filtered, message = search_results, "; ".join(messages) or None
    else:
        filtered, message = filter_batch(search_results, stats)
    if warning:
        message = f'{message}; {warning}' if message else warning
    return (filtered, token_saved, message)
