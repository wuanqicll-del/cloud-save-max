import re

from sqlalchemy.orm import Session

from app.core.errors import bad_request, not_found
from app.extensions.adapters.adapter_factory import AdapterFactory
from app.extensions.runtime.adapter_registry import AdapterRegistry
from app.extensions.runtime.account_manager import DatabaseAccountManager
from app.schemas.task_browse import SharePreviewIn, SharePreviewItemOut, SharePreviewOut
from app.services.drama.filters import ShareFilters
from app.services.drives.items import (
    is_dir as _bool_is_dir,
    item_fid as _pick_fid,
    item_name as _pick_name,
    item_fid_token,
    item_size as _pick_size,
    updated_at as _pick_updated_at,
    children_count,
    match_dir_fid,
)
from app.services.drives.accounts import get_enabled_account, pick_default_account_name
from app.services.tmdb.settings import get_or_create_tmdb_setting
from app.services.shares.listings import share_author, valid_detail


def _destination_files(db, payload, savepath, account_name) -> list[str]:
    dir_filename_list: list[str] = []
    if not savepath:
        return []
    dest_adapter = None
    # Resource shares are checked against the primary 115 library.
    dest_account = payload.primary_account_name if payload.aggregate else account_name
    account_row = get_enabled_account(db, dest_account) if dest_account else None
    if payload.aggregate and (not account_row or account_row.drive_type != '115'):
        raise not_found('DRIVE_ACCOUNT_NOT_FOUND', '115 主账号不存在或不可用')
    if account_row is not None:
        cfg = AdapterRegistry.parse_config_json(account_row.drive_type, account_row.config_json, account_row.cookie)
        cookie = AdapterRegistry.serialize_config(account_row.drive_type, cfg)
        dest_adapter = AdapterFactory.create_adapter(
            account_row.drive_type,
            cookie,
            0,
            config=cfg,
            account_name=account_row.name,
            no_login=False,
        )
        if dest_adapter is not None:
            try:
                ok = dest_adapter.init()
            except Exception:
                ok = None
            if not ok:
                dest_adapter = None
    normalized = re.sub(r"/+", "/", savepath)
    try:
        entries = dest_adapter.get_fids([normalized]) if dest_adapter is not None else []
        dest_fid = match_dir_fid(entries, normalized)
    except Exception:
        dest_fid = None
    if dest_fid:
        listing = (dest_adapter.ls_dir(dest_fid, max_items=2000) if dest_adapter is not None else {}) or {}
        dir_file_list = (((listing or {}).get("data") or {}).get("list")) or []
        for raw in dir_file_list:
            if _bool_is_dir(raw):
                continue
            name = _pick_name(raw)
            if name:
                dir_filename_list.append(name)
    return dir_filename_list


def _preview_item(it: dict) -> SharePreviewItemOut:
    return SharePreviewItemOut(
        fid=str(it["fid"]),
        fid_token=it.get("fid_token"),
        name=str(it["file_name"]),
        name_re=it.get("file_name_re"),
        is_dir=bool(it.get("dir")),
        updated_at=it.get("updated_at"),
        size=it.get("size"),
        children_count=it.get("include_items") if it.get("dir") else None,
        file_name=str(it["file_name"]),
        file_name_re=it.get("file_name_re"),
        file_name_saved=it.get("file_name_saved"),
        skip_reason=it.get('skip_reason'),
        rename_note=it.get('rename_note'),
        filtered_by_size=bool(it.get("filtered_by_size")) if it.get("filtered_by_size") else None,
        filtered_by_keyword=bool(it.get("filtered_by_keyword")) if it.get("filtered_by_keyword") else None,
        filtered_by_file_filter=bool(it.get("filtered_by_file_filter")) if it.get("filtered_by_file_filter") else None,
        filtered_by_file_date=bool(it.get("filtered_by_file_date")) if it.get("filtered_by_file_date") else None,
        filtered_by_filename_date=True if it.get('filtered_by_filename_date') else None,
        filtered_by_folder=it.get("filtered_by_folder") or None,
        filtered_by_search=bool(it.get("filtered_by_search")) if it.get("filtered_by_search") else None,
        priority_match=bool(it.get("priority_match")) if it.get("priority_match") else None,
        dir=bool(it.get("dir")),
        include_items=it.get("include_items") if it.get("dir") else None,
    )


def preview_share(payload: SharePreviewIn, db: Session) -> SharePreviewOut:
    drive_type = AdapterRegistry.detect_drive_type(payload.shareurl)
    if drive_type is None:
        raise bad_request('TASK_SHAREURL_INVALID', '无法识别的网盘分享链接')
    account_name = payload.account_name or pick_default_account_name(db, drive_type)
    if payload.account_name and get_enabled_account(db, payload.account_name) is None:
        raise not_found('DRIVE_ACCOUNT_NOT_FOUND', '指定账号不存在或不可用')
    manager = DatabaseAccountManager(db, no_login=True)
    task_payload = {"shareurl": payload.shareurl, "account_name": account_name}
    adapter = manager.get_adapter_for_task(task_payload, allow_inactive=True)
    if adapter is None:
        raise not_found('DRIVE_ACCOUNT_NOT_FOUND', '没有可用的驱动账号')
    if payload.aggregate and (drive_type == '115' or adapter.DRIVE_TYPE != drive_type or adapter.account_name != payload.account_name):
        raise bad_request('AGGREGATE_URL', '分享链接与所选资源网盘不匹配')
    pwd_id, passcode, extracted_pdir_fid, _ = adapter.extract_url(payload.shareurl)
    if not pwd_id:
        raise bad_request('TASK_SHAREURL_INVALID', '无法解析分享链接')
    token_response = adapter.get_stoken(pwd_id, passcode or '')
    stoken = ((token_response or {}).get("data") or {}).get("stoken")
    share_author_name = share_author(token_response)
    if not stoken:
        message = (token_response or {}).get("message") or "获取分享 token 失败"
        raise bad_request('TASK_SHARE_TOKEN_FAILED', str(message))
    pdir_fid = payload.pdir_fid if payload.pdir_fid is not None else (extracted_pdir_fid or "")

    def read(fid, full):
        response = adapter.get_detail(pwd_id, stoken, fid, fetch_share_full_path=int(full))
        if drive_type == 'baidu' and not valid_detail(response):
            message = response.get('message') if isinstance(response, dict) else None
            raise bad_request('TASK_SHARE_LIST_FAILED', message or '百度分享目录读取失败')
        return (response or {}).get('data')

    filters = ShareFilters(payload.model_dump())
    data, folder = filters.start(read, pdir_fid or '')
    branches = filters.priority_branches(read, pdir_fid or '', data, folder)
    if isinstance(data, dict):
        resolved = str(data.get("resolved_pdir_fid") or "").strip()
        if resolved:
            pdir_fid = resolved
    raw_items = (data.get("list") if isinstance(data, dict) else None) or []
    taskname = str(payload.taskname or "")
    pattern = str(payload.pattern or "")
    replace = str(payload.replace or "")
    savepath = str(payload.savepath or "").strip().rstrip("/")
    ignore_ext = bool(payload.ignore_extension)

    get_or_create_tmdb_setting(db)
    dir_filename_list = _destination_files(db, payload, savepath, account_name)

    from app.extensions.runtime.rename_engine import build_rename_engine
    from app.services.drama.episodes import render_files

    preview_task_data = {
        'extra': {'aggregate': payload.aggregate},
        "taskname": taskname,
        "pattern": pattern,
        "replace": replace,
        "addition": {"rename_mode": str(payload.rename_mode or "").strip()},
        "task_uid": str(payload.task_uid or "").strip(),
        "tmdb_id": payload.tmdb_id,
        "tmdb_media_type": payload.tmdb_media_type,
    }
    preview_list: list[dict] = []
    eligible = []
    for raw in raw_items:
        fid = _pick_fid(raw)
        file_name = _pick_name(raw)
        if not fid or not file_name:
            continue
        is_dir = _bool_is_dir(raw)
        updated_at = _pick_updated_at(raw)
        size = _pick_size(raw)
        include_items = children_count(raw) if is_dir else None

        item: dict = {
            "fid": fid,
            "fid_token": item_fid_token(raw),
            "file_name": file_name,
            "dir": is_dir,
            "updated_at": updated_at,
            "size": size,
            "include_items": include_items,
            "file_name_re": None,
            "file_name_saved": None,
        }

        preview_list.append(item)
        if is_dir:
            child = filters.child(folder, file_name, updated_at)
            if child.blocked:
                item['filtered_by_folder'] = child.blocked
            elif branches and fid not in branches:
                item['skip_reason'] = '当前范围已锁定其他优先目录，可单独指定此目录'
            elif branches and not child.priority:
                item['rename_note'] = '仅使用其中的优先子目录'
            else:
                item['priority_match'] = child.priority
                if child.local_skip:
                    item['rename_note'] = f'{child.local_skip}，继续检查子目录'
        elif branches:
            item['filtered_by_folder'] = '当前范围已锁定优先目录'
        elif folder.blocked or folder.local_skip:
            item['filtered_by_folder'] = folder.blocked or folder.local_skip
        elif flag := filters.file_flag(item):
            item[flag] = True
        else:
            eligible.append(item)

    # Limit the response, not the inputs used for numbering and conflict resolution.
    if eligible:
        try:
            mr = build_rename_engine(db, task_data=preview_task_data, names=(f['file_name'] for f in eligible))
            render_files(eligible, mr, known=dir_filename_list, ignore_ext=ignore_ext, filters=filters)
            if len(filters.levels) > 1:
                for item in eligible:
                    if item.get('file_name_re'):
                        label = filters.tier_label(filters.tier(item)) + ' 档'
                        item['rename_note'] = ' · '.join(filter(None, (label, item.get('rename_note'))))
        except re.error as e:
            raise bad_request('TASK_REGEX_INVALID', f'pattern 正则不合法: {e}')

    items = [_preview_item(it) for it in preview_list[:payload.max_items]]
    return SharePreviewOut(
        drive_type=str(drive_type),
        suggested_account_name=account_name,
        pwd_id=str(pwd_id),
        pdir_fid=str(pdir_fid or ""),
        share_author_name=share_author_name or None,
        folder_filter_reason=folder.blocked or None,
        items=items,
    )
