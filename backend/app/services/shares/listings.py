from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.extensions.runtime.account_manager import DatabaseAccountManager
from app.extensions.runtime.adapter_registry import AdapterRegistry
from app.models.drive_account import DriveAccount
from app.services.drama.filters import FileGroup, ShareFilters


def preview_accounts(db: Session, drive_type: str) -> list[DriveAccount]:
    rows = db.scalars(select(DriveAccount).where(DriveAccount.enabled.is_(True), DriveAccount.drive_type == drive_type))
    # Preview prefers a default account before comparing probe status.
    return sorted(rows, key=lambda row: (not row.is_default, row.runtime_status != "active", row.id))


def unique_urls(urls: list[str]) -> list[str]:
    return list(dict.fromkeys(url for raw in urls if (url := str(raw or "").strip())))


def valid_detail(response):
    return (isinstance(response, dict) and response.get('code') in (None, 0, '0')
            and response.get('status') in (None, 200, '200'))


def share_author(token_response, default="") -> str:
    author = ((token_response or {}).get("data") or {}).get("author")
    if not isinstance(author, dict):
        return default
    return (author.get("nick_name") or author.get("nickname") or author.get("user_name") or author.get("name") or "").strip()


def fetch_share_file_list_grouped(
    db: Session,
    shareurl: str,
    account_name: str | None = None,
    *, filters: ShareFilters, stats: dict | None = None, share_cache=None,
) -> list[FileGroup]:
    drive_type = AdapterRegistry.detect_drive_type(shareurl)
    if drive_type is None:
        return []

    if not account_name:
        rows = preview_accounts(db, drive_type)
        if not rows:
            return []
        account_name = str(getattr(rows[0], "name", "") or "").strip()

    manager = DatabaseAccountManager(db, no_login=True)
    task_payload = {"shareurl": shareurl, "account_name": account_name}
    adapter = manager.get_adapter_for_task(task_payload, allow_inactive=True)
    if adapter is None:
        return []

    if not bool(getattr(adapter, "is_active", False)):
        try:
            adapter.init()
        except Exception:
            return []

    try:
        pwd_id, passcode, extracted_pdir_fid, _ = adapter.extract_url(shareurl)
    except Exception:
        return []

    if not pwd_id:
        return []

    try:
        token_response = adapter.get_stoken(pwd_id, passcode or "")
    except Exception:
        return []

    stoken = ((token_response or {}).get("data") or {}).get("stoken")
    if not stoken:
        return []

    def read(fid: str, full: bool):
        try:
            response = adapter.get_detail(pwd_id, stoken, fid, fetch_share_full_path=int(full))
        except Exception:
            return None
        if not valid_detail(response):
            return None
        return (response or {}).get('data')

    if share_cache is not None:
        read = share_cache.reader(adapter, pwd_id, passcode, read)
    return filters.collect(read, str(extracted_pdir_fid or ''), stats=stats)
