import re

from sqlalchemy.orm import Session

from app.core.errors import bad_request, not_found
from app.extensions.runtime.adapter_registry import AdapterRegistry
from app.extensions.runtime.account_manager import DatabaseAccountManager
from app.schemas.task_browse import (
    DriveBrowseIn,
    DriveBrowseItemOut,
    DriveBrowseOut,
    DriveBrowsePathOut,
    DriveMkdirIn,
    DriveMkdirOut,
)
from app.services.drives.items import (
    is_dir as _bool_is_dir,
    item_fid as _pick_fid,
    item_name as _pick_name,
    item_size as _pick_size,
    updated_at as _pick_updated_at,
    children_count,
    match_dir_fid,
)
from app.services.drives.accounts import get_enabled_account, pick_default_account, pick_default_account_name


def resolve_account(db: Session, account_name: str | None, shareurl: str | None) -> tuple[str, str | None]:
    if account_name:
        account = get_enabled_account(db, account_name)
        if account is None:
            raise not_found("DRIVE_ACCOUNT_NOT_FOUND", "指定账号不存在或不可用")
        return account_name, str(account.drive_type)
    if shareurl:
        drive_type = AdapterRegistry.detect_drive_type(shareurl)
        if drive_type is None:
            raise bad_request("TASK_SHAREURL_INVALID", "无法识别的网盘分享链接")
        default = pick_default_account_name(db, drive_type)
        if default:
            return default, drive_type
    else:
        account = pick_default_account(db)
        if account and account.name:
            return account.name, str(account.drive_type)
    raise not_found("DRIVE_ACCOUNT_NOT_FOUND", "没有可用的驱动账号")


def drive_adapter(db: Session, account_name: str, shareurl: str | None):
    manager = DatabaseAccountManager(db)
    task_payload = {"shareurl": shareurl or "", "account_name": account_name}
    manager.init_for_tasks([task_payload])
    adapter = manager.get_adapter_for_task(task_payload)
    if adapter is None:
        raise not_found("DRIVE_ACCOUNT_NOT_FOUND", "没有可用的驱动账号")
    return adapter


def resolve_drive_directory(adapter, path: str, *, empty_path: str = "") -> tuple[str | None, list[dict[str, str]]]:
    if path in ("/", "0"):
        return "0", []
    if "/" not in path:
        return path, []
    normalized = re.sub(r"/+", "/", path)
    if not normalized.startswith("/"):
        normalized = "/" + normalized
    normalized = normalized.rstrip("/") or empty_path
    fid = match_dir_fid(adapter.get_fids([normalized]), normalized)
    segments = [part for part in normalized.split("/") if part]
    if not segments:
        return fid, []
    parents = ["/" + "/".join(segments[:i + 1]) for i in range(len(segments))]
    by_path = {}
    for item in adapter.get_fids(parents) or []:
        parent = item.get("file_path") or item.get("path") or item.get("filePath")
        if parent and item.get("fid"):
            by_path[str(parent)] = str(item["fid"])
    return fid, [{"fid": by_path[parent], "name": name} for parent, name in zip(parents, segments) if parent in by_path]


def _baidu_list_error(reason):
    # Both exceptions and ls_dir messages can contain the full request URL.
    if "限流" in str(reason):
        return bad_request("DRIVE_LIST_FAILED", "百度请求被限流，请稍后重试")
    if "分页" in str(reason):
        return bad_request("DRIVE_LIST_FAILED", "百度目录分页不完整，请稍后重试")
    return bad_request("DRIVE_LIST_FAILED", "百度目录读取失败，请稍后重试")


def browse_drive(payload: DriveBrowseIn, db: Session):
    payload.account_name, drive_type = resolve_account(db, payload.account_name, payload.shareurl)
    adapter = drive_adapter(db, payload.account_name, payload.shareurl)
    dir_path = str(payload.dir_path or "").strip() or "/"
    try:
        pdir_fid, parents = resolve_drive_directory(adapter, dir_path)
        listing = adapter.ls_dir(str(pdir_fid), max_items=payload.max_items) if pdir_fid else None
    except Exception as exc:
        if drive_type != "baidu":
            raise
        raise _baidu_list_error(exc) from exc
    paths = [DriveBrowsePathOut(**parent) for parent in parents]
    if not pdir_fid:
        return DriveBrowseOut(
            account_name=str(payload.account_name),
            drive_type=str(drive_type) if drive_type else None,
            dir_path=dir_path,
            exists=False,
            pdir_fid=None,
            items=[],
            paths=paths,
        )

    if drive_type == "baidu":
        data = listing.get("data") if isinstance(listing, dict) else None
        if (not isinstance(data, dict) or not isinstance(data.get("list"), list)
                or listing.get("code") not in (0, "0")):
            message = listing.get("message") if isinstance(listing, dict) else None
            raise _baidu_list_error(message)
    raw_items = (((listing or {}).get("data") or {}).get("list")) or []
    items: list[DriveBrowseItemOut] = []
    for raw in raw_items[: payload.max_items]:
        fid = _pick_fid(raw)
        name = _pick_name(raw)
        if not fid or not name:
            continue
        is_dir = _bool_is_dir(raw)
        items.append(
            DriveBrowseItemOut(
                fid=fid,
                name=name,
                is_dir=is_dir,
                updated_at=_pick_updated_at(raw),
                size=_pick_size(raw),
                include_items=children_count(raw) if is_dir else None,
                file_name=name,
                dir=is_dir,
            )
        )
    return DriveBrowseOut(
        account_name=str(payload.account_name),
        drive_type=str(drive_type) if drive_type else None,
        dir_path=dir_path,
        exists=True,
        pdir_fid=str(pdir_fid),
        items=items,
        paths=paths,
    )


def make_directory(payload: DriveMkdirIn, db: Session):
    if not payload.account_name and not payload.shareurl:
        raise bad_request('TASK_ACCOUNT_REQUIRED', '缺少 account_name 或 shareurl')
    payload.account_name, _ = resolve_account(db, payload.account_name, payload.shareurl)
    adapter = drive_adapter(db, payload.account_name, payload.shareurl)
    response = adapter.mkdir(payload.dir_path)
    return DriveMkdirOut(account_name=str(payload.account_name), dir_path=payload.dir_path, response=response or {})
