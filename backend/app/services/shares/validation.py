from __future__ import annotations

import threading
from typing import Any

from cachetools import TTLCache
from sqlalchemy.orm import Session

from app.extensions.runtime.account_manager import DatabaseAccountManager
from app.extensions.runtime.adapter_registry import AdapterRegistry
from app.models.drive_account import DriveAccount
from app.services.drama.filters import ROOTS
from app.services.shares.listings import preview_accounts, unique_urls, valid_detail, share_author
from app.services.shares.settings import preview_cache_ttl, validation_batch_size
from app.schemas.task_browse import ShareValidateItemOut, ShareValidateOut


_validate_cache_ttl = 300
_validate_cache: TTLCache[str, Any] = TTLCache(maxsize=2000, ttl=_validate_cache_ttl)
_validate_cache_lock = threading.Lock()


def _update_validate_cache_ttl() -> None:
    global _validate_cache, _validate_cache_ttl
    ttl = preview_cache_ttl()
    if ttl != _validate_cache_ttl:
        _validate_cache_ttl = ttl
        _validate_cache = TTLCache(maxsize=2000, ttl=ttl)


def clear_validation_cache() -> None:
    with _validate_cache_lock:
        _validate_cache.clear()


def validate_share_links_streaming(db: Session, shareurls: list[str], *, share_cache=None, account_name=None, needs_path=False):
    """生成器版本：验证完一个链接立即返回结果，不等全部完成。"""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    urls = unique_urls(shareurls)
    if not urls:
        return

    # 缓存查找
    _update_validate_cache_ttl()
    cached_items: list[ShareValidateItemOut] = []
    uncached_urls: list[str] = []
    with _validate_cache_lock:
        for url in urls:
            hit = _validate_cache.get(url)
            if hit is not None:
                cached_items.append(hit)
            else:
                uncached_urls.append(url)

    yield from cached_items

    if not uncached_urls:
        return

    def _safe_error(e: Exception) -> str:
        text = f"{type(e).__name__}: {str(e)}"
        return text.strip() or type(e).__name__

    per_drive: dict[str, list[str]] = {}
    for url in uncached_urls:
        drive_type = AdapterRegistry.detect_drive_type(url)
        if drive_type is None:
            yield ShareValidateItemOut(shareurl=url, ok=False, message="无法识别的网盘分享链接")
            continue
        # Other drives remain selectable without claiming a successful link check.
        if drive_type == "quark":
            per_drive.setdefault(str(drive_type), []).append(url)
        else:
            yield ShareValidateItemOut(shareurl=url, ok=True)

    if not per_drive:
        return

    # 预先查询所有可用账号（避免线程内访问数据库）
    accounts_by_drive: dict[str, list[DriveAccount]] = {}
    for drive_type in per_drive:
        try:
            rows = preview_accounts(db, drive_type)
            if account_name:
                rows.sort(key=lambda row: row.name != account_name)
            accounts_by_drive[drive_type] = rows
        except Exception:
            accounts_by_drive[drive_type] = []

    manager = DatabaseAccountManager(db, no_login=True)

    def _validate_single_url(url: str, drive_type: str) -> ShareValidateItemOut:
        """验证单个链接"""
        candidates = accounts_by_drive.get(drive_type, [])
        if not candidates:
            return ShareValidateItemOut(shareurl=url, ok=False, message="没有可用的驱动账号")

        ok = False
        author_name = ""
        last_error: str | None = None
        for account in candidates:
            name = str(getattr(account, "name", "") or "").strip()
            if not name:
                last_error = "账号名称为空"
                continue
            adapter = manager.manager.get_adapter(name)
            if adapter is None:
                last_error = f"账号 {name}: 不可用"
                continue
            if (not bool(getattr(adapter, "is_active", False))) and (not bool(getattr(adapter, "no_login", False))):
                try:
                    init_ok = adapter.init()
                except Exception:
                    init_ok = None
                if not init_ok:
                    last_error = f"账号 {name}: 初始化失败"
                    continue
            try:
                pwd_id, passcode, pdir_fid, _ = adapter.extract_url(url)
            except Exception as e:
                last_error = _safe_error(e)
                break
            if not pwd_id:
                last_error = "无法解析分享链接"
                break
            try:
                token_response = adapter.get_stoken(pwd_id, passcode or "")
            except Exception as e:
                last_error = f"账号 {name}: {_safe_error(e)}"
                continue
            stoken = ((token_response or {}).get("data") or {}).get("stoken")
            author_name = share_author(token_response, default=author_name)
            if not stoken:
                message = (token_response or {}).get("message") or "获取分享 token 失败"
                last_error = f"账号 {name}: {str(message)}"
                continue
            def read(fid, full):
                response = adapter.get_detail(pwd_id, stoken, fid, fetch_share_full_path=int(full))
                if not valid_detail(response):
                    raise ValueError((response or {}).get('message') or '读取分享目录失败')
                return response.get('data')

            try:
                if share_cache is not None:
                    read = share_cache.reader(adapter, pwd_id, passcode, read)
                fid = str(pdir_fid or '')
                listing = read(fid, needs_path and fid not in ROOTS)
            except Exception as e:
                last_error = f"账号 {name}: {_safe_error(e)}"
                continue
            raw_items = (listing or {}).get('list') or []
            if raw_items:
                ok = True
                break
            else:
                last_error = '链接内容为空'
                continue

        result = ShareValidateItemOut(
            shareurl=url,
            ok=ok,
            verified=ok,
            share_author_name=author_name or None,
            message=None if ok else (last_error or "没有可用账号"),
        )
        # 缓存
        with _validate_cache_lock:
            _validate_cache[url] = result
        return result

    batch_size = validation_batch_size(db)

    # 并行验证，完成一个立即返回一个
    for drive_type, dt_urls in per_drive.items():
        if not accounts_by_drive.get(drive_type):
            for url in dt_urls:
                yield ShareValidateItemOut(shareurl=url, ok=False, message="没有可用的驱动账号")
            continue
        with ThreadPoolExecutor(max_workers=batch_size) as executor:
            future_map = {executor.submit(_validate_single_url, url, drive_type): url for url in dt_urls}
            for future in as_completed(future_map):
                try:
                    result = future.result()
                    yield result
                except Exception as e:
                    url = future_map[future]
                    yield ShareValidateItemOut(shareurl=url, ok=False, message=_safe_error(e))


def validate_share_links(db: Session, shareurls: list[str]) -> ShareValidateOut:
    """轻量级验证：只检查链接有效性 + 提取分享者信息，不做视频解析。"""
    items = list(validate_share_links_streaming(db, shareurls))
    return ShareValidateOut(items=items)
