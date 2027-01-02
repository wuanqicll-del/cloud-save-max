from __future__ import annotations

import re
from datetime import datetime
from typing import Any, TYPE_CHECKING

from sqlalchemy.orm import Session

from app.services.drives.items import item_fid as _pick_fid, item_name as _pick_name
from app.services.telegram_bot import editor, shares
from app.services.telegram_bot.formatters import button, file_size_text, keyboard, nested_value as _get_nested
from app.services.telegram_bot.session_store import load_session_data, save_session_data

if TYPE_CHECKING:
    from app.services.telegram_bot.handlers import TelegramBotHandler


def _bool_is_dir(payload: dict[str, Any]) -> bool:
    if payload.get("is_dir") is not None:
        return bool(payload.get("is_dir"))
    if payload.get("isdir") is not None:
        return str(payload.get("isdir")) in ("1", "true", "True")
    if payload.get("dir") is not None:
        return bool(payload.get("dir"))
    if payload.get("kind") in ("folder", "dir", "directory"):
        return True
    if payload.get("type") in ("folder", "dir"):
        return True
    if payload.get("type") in ("file",):
        return False
    if payload.get("file_type") is not None:
        value = str(payload.get("file_type"))
        if value in ("0", "dir", "folder"):
            return True
        if value in ("1", "file"):
            return False
    return False


def _pick_updated_at(payload: dict[str, Any]) -> Any | None:
    return payload.get("updated_at") or payload.get("modified_at") or payload.get("mtime") or payload.get("update_time")


def _pick_size(payload: dict[str, Any]) -> int | None:
    value = payload.get("size")
    if value is None:
        return None
    try:
        return int(value)
    except Exception:
        return None


def drive_items(adapter: Any, pdir_fid: str, max_items: int) -> list[dict[str, Any]]:
    listing = adapter.ls_dir(str(pdir_fid), max_items=int(max_items))
    raw_items = (((listing or {}).get("data") or {}).get("list")) or []
    items: list[dict[str, Any]] = []
    for raw in raw_items[: int(max_items)]:
        fid = _pick_fid(raw)
        name = _pick_name(raw)
        if not fid or not name:
            continue
        items.append(
            {
                "fid": fid,
                "name": name,
                "is_dir": _bool_is_dir(raw),
                "updated_at": _pick_updated_at(raw),
                "size": _pick_size(raw),
                "include_items": raw.get("children_count") or raw.get("include_items"),
            }
        )
    items.sort(key=lambda x: (not bool(x.get("is_dir")), str(x.get("name") or "").lower()))
    return items


def _local_parent_path(path: str) -> str:
    normalized = str(path or "").strip().replace("\\", "/").strip("/")
    if not normalized:
        return ""
    if "/" not in normalized:
        return ""
    return normalized.rsplit("/", 1)[0]


def _remote_parent_path(path: str) -> str:
    normalized = str(path or "").strip() or "/"
    normalized = "/" + "/".join([p for p in normalized.split("/") if p])
    if normalized == "/":
        return "/"
    parts = [p for p in normalized.split("/") if p]
    if len(parts) <= 1:
        return "/"
    return "/" + "/".join(parts[:-1])


def _task_shareurl(shareurl: str, fid: str | None = None) -> str:
    raw = str(shareurl or "").strip()
    target_fid = str(fid or "").strip()
    if not raw:
        return raw
    if "yun.139.com" in raw or "caiyun.139.com" in raw:
        head, sep, frag = raw.partition("#")
        if sep:
            frag_path, frag_query = (frag.split("?", 1) + [""])[:2]
            pairs = [p for p in frag_query.split("&") if p and not p.startswith("fid=")]
            if target_fid and target_fid not in ("0", "root"):
                pairs.append(f"fid={target_fid}")
            next_frag = frag_path if not pairs else f"{frag_path}?{'&'.join(pairs)}"
            return f"{head}#{next_frag}".strip()
        head = re.sub(r"([?&])fid=[^&#]*", r"\1", head)
        head = re.sub(r"[?&]+$", "", head)
        head = re.sub(r"\?&", "?", head)
        if target_fid and target_fid not in ("0", "root"):
            head = f"{head}{'&' if '?' in head else '?'}fid={target_fid}"
        return head.strip()
    if not target_fid or target_fid == "0":
        match = re.search(r".*s/[a-zA-Z0-9\-_]+(\?[^#]*)?", raw)
        return str(match.group(0) if match else raw.split("#")[0]).strip()
    if target_fid in raw:
        match = re.search(rf".*/{re.escape(target_fid)}[^/]*", raw)
        if match:
            return str(match.group(0) or "").strip() or raw
    return f"{raw.split('#')[0]}#/list/share/{target_fid}"


def _display_datetime(value: Any) -> str:
    if value in (None, ""):
        return "-"
    raw = str(value).strip()
    if not raw:
        return "-"
    try:
        number = float(raw)
        if number > 0:
            if number > 1e12:
                number /= 1000.0
            dt = datetime.fromtimestamp(number)
            return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return raw


def _preview_lines(items: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    preview_items = items[:12]
    if preview_items:
        lines.append("")
        lines.append("当前目录内容")
        for item in preview_items:
            if reason := item.get('filter_reason'):
                lines.append(f"× {shares.short_link_text(item.get('name') or '-', 36)} · {reason}")
                continue
            if bool(item.get("is_dir")):
                count = int(item.get("children_count") or item.get("include_items") or 0) or None
                suffix = f" · {count} 项" if count is not None else ""
                updated = str(item.get("updated_at_display") or _display_datetime(item.get("updated_at"))).strip()
                time_text = f" · {updated}" if updated else ""
                lines.append(f"📁 {str(item.get('name') or '-')}{suffix}{time_text}")
            else:
                original = str(item.get("file_name") or item.get("name") or "-")
                renamed = str(item.get("file_name_re") or item.get("file_name_saved") or "x")
                size_text = file_size_text(item.get("size"))
                updated = str(item.get("updated_at_display") or _display_datetime(item.get("updated_at"))).strip()
                lines.append(f"📄 {shares.short_link_text(original, 52)}")
                lines.append(f"   -> {shares.short_link_text(renamed, 52)}")
                lines.append(f"   {size_text} · {updated}")
    return lines


def task_preview_kwargs(draft: dict[str, Any]) -> dict[str, Any]:
    tmdb_id_raw = _get_nested(draft, "tmdb_id")
    tmdb_id = None
    if tmdb_id_raw not in (None, "", 0):
        try:
            tmdb_id = int(tmdb_id_raw)
        except Exception:
            tmdb_id = None
    ignore_extension = _get_nested(draft, "ignore_extension")
    return {
        "taskname": str(_get_nested(draft, "taskname") or "").strip() or None,
        "pattern": str(_get_nested(draft, "pattern") or "").strip() or None,
        "replace": str(_get_nested(draft, "replace") or "").strip() or None,
        "savepath": str(_get_nested(draft, "savepath") or "").strip() or None,
        "ignore_extension": bool(ignore_extension) if ignore_extension is not None else None,
        "tmdb_id": tmdb_id,
        "tmdb_media_type": str(_get_nested(draft, "tmdb_media_type") or "").strip() or None,
        "addition": draft.get("addition") or {},
    }


def show_task_share_browser(bot: TelegramBotHandler, db: Session, chat_id: int, *, message_id: int | None = None) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    draft = dict(ctx.get("draft") or {})
    shareurl = str(_get_nested(draft, "shareurl") or "").strip()
    if not shareurl:
        raise ValueError("请先填写分享链接")
    root_shareurl = str(ctx.get("share_root_shareurl") or _task_shareurl(shareurl, "0")).strip() or shareurl
    stack = list(ctx.get("share_browse_stack") or [])
    current_pdir_fid = str((stack[-1] or {}).get("pdir_fid") or "").strip() if stack else str(editor.extract_task_share_fid(shareurl) or "").strip()
    payload = bot._actions(db).preview_task_share(
        shareurl=root_shareurl,
        account_name=_get_nested(draft, "account_name"),
        pdir_fid=current_pdir_fid or None,
        max_items=200,
        **task_preview_kwargs(draft),
    )
    current_shareurl = str(payload.get("resolved_shareurl") or _task_shareurl(root_shareurl, payload.get("pdir_fid"))).strip() or root_shareurl
    current_fid = str(payload.get("pdir_fid") or "").strip()
    if not stack:
        if current_fid and current_fid != "0":
            stack = [{"name": "当前目录", "pdir_fid": current_fid}]
        else:
            stack = []
    items = list(payload.get("items") or [])
    rows: list[list[dict[str, str]]] = []
    current_folder_label = editor.share_folder_label(current_shareurl, stack)
    dir_items = [x for x in items if x.get('is_dir') and not x.get('filtered_by_folder')]
    lines = [
        "选择分享目录",
        f"目录: {current_folder_label}",
        f"执行账号: {str(payload.get('suggested_account_name') or payload.get('account_name') or '自动')}",
    ]
    if stack:
        rows.append([button("⬆️ 上一级", "brw", "share", "up")])
    blocked = payload.get('folder_filter_reason')
    if blocked:
        lines.append(str(blocked))
    else:
        rows.append([button("✅ 选择当前目录", "brw", "share", "sel"), button("🔄 刷新", "brw", "share", "refresh")])
    for idx, item in enumerate(dir_items):
        rows.append([button(f"[DIR] {str(item.get('name') or '')[:26]}", "brw", "share", "open", idx)])
    lines.extend(_preview_lines(items))
    ctx["share_dir_items"] = dir_items
    editor.set_nested(draft, "__share_folder_label__", current_folder_label)
    rows.append([button("✏️ 返回编辑器", "brw", "share", "back"), button("🏠 首页", "home")])
    mid = bot._edit_or_send(chat_id, "\n".join(lines), message_id=message_id or session.last_message_id, reply_markup=keyboard(rows))
    ctx["draft"] = draft
    ctx["share_root_shareurl"] = root_shareurl
    ctx["share_browse_shareurl"] = current_shareurl
    ctx["share_browse_stack"] = stack
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, scene="task_share_browser", step="idle", context=ctx, last_message_id=mid)
    db.commit()


def show_task_drive_browser(bot: TelegramBotHandler, db: Session, chat_id: int, *, message_id: int | None = None) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    draft = dict(ctx.get("draft") or {})
    browse_path = str(ctx.get("browse_path") or _get_nested(draft, "savepath") or "/")
    payload = bot._actions(db).browse_task_drive(
        dir_path=browse_path,
        account_name=_get_nested(draft, "account_name"),
        shareurl=_get_nested(draft, "shareurl"),
        max_items=20,
    )
    rows: list[list[dict[str, str]]] = []
    if payload.get("dir_path") not in {"", "/"}:
        rows.append([button("⬆️ 上一级", "brw", "task", "up")])
    rows.append([button("✅ 选择当前目录", "brw", "task", "sel"), button("🔄 刷新", "brw", "task", "refresh")])
    for idx, item in enumerate(payload.get("items") or []):
        prefix = "[DIR] " if item.get("is_dir") else "[FILE] "
        rows.append([button(f"{prefix}{str(item.get('name') or '')[:26]}", "brw", "task", "open", idx)])
    rows.append([button("✏️ 返回编辑器", "brw", "task", "back"), button("🏠 首页", "home")])
    text_lines = [
        "选择任务保存目录",
        f"账号: {payload.get('account_name') or '-'}",
        f"路径: {payload.get('dir_path') or '/'}",
    ]
    if not payload.get("exists"):
        text_lines.append("当前路径不存在，可先返回后手动输入。")
    mid = bot._edit_or_send(chat_id, "\n".join(text_lines), message_id=message_id or session.last_message_id, reply_markup=keyboard(rows))
    ctx["browse_path"] = payload.get("dir_path") or "/"
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, scene="task_browser", step="idle", context=ctx, last_message_id=mid)
    db.commit()


def show_sync_path_browser(bot: TelegramBotHandler, db: Session, chat_id: int, *, field: str, message_id: int | None = None) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    draft = dict(ctx.get("draft") or {})
    path_type = str(_get_nested(draft, field.replace(".path", ".type")) or "")
    browse_key = f"browse_path:{field}"
    browse_path = str(ctx.get(browse_key) or _get_nested(draft, field) or ("" if path_type == "local" else "/"))
    payload = bot._actions(db).browse_sync_path(path_type=path_type, dir_path=browse_path, max_items=20)
    rows: list[list[dict[str, str]]] = []
    dir_path = str(payload.get("dir_path") or "")
    is_root = dir_path in {"", "/"}
    if not is_root:
        rows.append([button("⬆️ 上一级", "brw", "sync", "up")])
    if not (path_type == "local" and dir_path == ""):
        rows.append([button("✅ 选择当前目录", "brw", "sync", "sel"), button("🔄 刷新", "brw", "sync", "refresh")])
    else:
        rows.append([button("🔄 刷新", "brw", "sync", "refresh")])
    for idx, item in enumerate(payload.get("items") or []):
        prefix = "[DIR] " if item.get("is_dir") else "[FILE] "
        rows.append([button(f"{prefix}{str(item.get('name') or '')[:26]}", "brw", "sync", "open", idx)])
    rows.append([button("✏️ 返回编辑器", "brw", "sync", "back"), button("🏠 首页", "home")])
    text_lines = [
        f"选择同步路径: {field}",
        f"类型: {path_type}",
        f"路径: {dir_path or '/'}",
    ]
    if path_type == "local" and dir_path == "":
        text_lines.append("本地根目录仅用于浏览，请继续进入子目录后再选择。")
    if not payload.get("exists"):
        text_lines.append("当前路径不存在，可先返回后手动输入。")
    mid = bot._edit_or_send(chat_id, "\n".join(text_lines), message_id=message_id or session.last_message_id, reply_markup=keyboard(rows))
    ctx["browse_field"] = field
    ctx[browse_key] = dir_path
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, scene="sync_browser", step="idle", context=ctx, last_message_id=mid)
    db.commit()


def dispatch_browser(bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    mode = parts[0] if parts else ""
    action = parts[1] if len(parts) > 1 else "refresh"
    if mode == "task":
        _dispatch_drive(bot, db, chat_id, message_id, ctx, action, parts)
    elif mode in {"share", "start"}:
        _dispatch_share(bot, db, chat_id, message_id, ctx, action, parts)
    elif mode == "sync":
        _dispatch_sync_path(bot, db, chat_id, message_id, ctx, action, parts)
    else:
        raise ValueError("不支持的浏览动作")


def _directory(items: list[dict[str, Any]], idx: int) -> dict[str, Any]:
    if idx < 0 or idx >= len(items):
        raise ValueError("目录项不存在")
    item = items[idx]
    if not item.get("is_dir"):
        raise ValueError("只能选择目录")
    return item


def _dispatch_drive(
    bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, ctx: dict[str, Any], action: str, parts: list[str]
) -> None:
    current_path = str(ctx.get("browse_path") or "/")
    if action == "up":
        ctx["browse_path"] = _remote_parent_path(current_path)
    elif action == "open":
        idx = int(parts[2]) if len(parts) > 2 else -1
        payload = bot._actions(db).browse_task_drive(
            dir_path=current_path,
            account_name=_get_nested(ctx.get("draft") or {}, "account_name"),
            shareurl=_get_nested(ctx.get("draft") or {}, "shareurl"),
            max_items=20,
        )
        items = list(payload.get("items") or [])
        item = _directory(items, idx)
        next_path = f"{current_path.rstrip('/')}/{item.get('name')}".replace("//", "/") if current_path not in {"", "/"} else f"/{item.get('name')}"
        ctx["browse_path"] = next_path
    elif action in {"sel", "back"}:
        if action == "sel":
            draft = dict(ctx.get("draft") or {})
            draft["savepath"] = current_path
            ctx["draft"] = draft
        ctx.pop("browse_path", None)
        editor.return_to_editor(bot, db, chat_id, message_id, kind="task", ctx=ctx)
        return
    elif action != "refresh":
        raise ValueError("不支持的浏览动作")
    if action in {"open", "up"}:
        save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, context=ctx)
        db.commit()
    show_task_drive_browser(bot, db, chat_id, message_id=message_id)


def _dispatch_share(
    bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, ctx: dict[str, Any], action: str, parts: list[str]
) -> None:
    draft = dict(ctx.get("draft") or {})
    root_shareurl = str(ctx.get("share_root_shareurl") or _task_shareurl(_get_nested(draft, "shareurl"), "0")).strip()
    current_shareurl = str(ctx.get("share_browse_shareurl") or _get_nested(draft, "shareurl") or "").strip()
    stack = list(ctx.get("share_browse_stack") or [])
    if action == "open":
        idx = int(parts[2]) if len(parts) > 2 else -1
        items = list(ctx.get("share_dir_items") or [])
        if idx < 0 or idx >= len(items):
            raise ValueError("目录项不存在")
        item = dict(items[idx] or {})
        if not item.get("is_dir"):
            raise ValueError("只能选择目录")
        target_fid = str(item.get("fid") or "")
        stack.append({"name": str(item.get("name") or ""), "pdir_fid": target_fid})
    elif action == "up":
        if stack:
            stack.pop()
        target_fid = str((stack[-1] or {}).get("pdir_fid") or "0") if stack else "0"
    elif action in {"sel", "back"}:
        if action == "sel":
            draft["shareurl"] = current_shareurl
            draft["__share_folder_label__"] = editor.share_folder_label(current_shareurl, stack)
            ctx["draft"] = draft
        editor.clear_share_browser(ctx)
        editor.return_to_editor(bot, db, chat_id, message_id, kind="task", ctx=ctx)
        return
    elif action == "refresh":
        show_task_share_browser(bot, db, chat_id, message_id=message_id)
        return
    else:
        raise ValueError("不支持的浏览动作")
    ctx["share_browse_stack"] = stack
    ctx["share_browse_shareurl"] = _task_shareurl(root_shareurl, target_fid)
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, context=ctx)
    db.commit()
    show_task_share_browser(bot, db, chat_id, message_id=message_id)


def _dispatch_sync_path(
    bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, ctx: dict[str, Any], action: str, parts: list[str]
) -> None:
    field = str(ctx.get("browse_field") or "")
    if not field:
        raise ValueError("缺少浏览字段")
    browse_key = f"browse_path:{field}"
    current_path = str(ctx.get(browse_key) or "")
    draft = dict(ctx.get("draft") or {})
    path_type = str(_get_nested(draft, field.replace(".path", ".type")) or "")
    if action == "up":
        ctx[browse_key] = _local_parent_path(current_path) if path_type == "local" else _remote_parent_path(current_path)
    elif action == "open":
        idx = int(parts[2]) if len(parts) > 2 else -1
        payload = bot._actions(db).browse_sync_path(path_type=path_type, dir_path=current_path, max_items=20)
        item = _directory(list(payload.get("items") or []), idx)
        ctx[browse_key] = str(item.get("path") or "")
    elif action in {"sel", "back"}:
        if action == "sel":
            if path_type == "local" and current_path == "":
                raise ValueError("请先进入本地子目录后再选择")
            editor.set_nested(draft, field, current_path)
            ctx["draft"] = draft
        ctx.pop(browse_key, None)
        ctx.pop("browse_field", None)
        editor.return_to_editor(bot, db, chat_id, message_id, kind="sync", ctx=ctx)
        return
    elif action != "refresh":
        raise ValueError("不支持的浏览动作")
    if action in {"open", "up"}:
        save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, context=ctx)
        db.commit()
    show_sync_path_browser(bot, db, chat_id, field=field, message_id=message_id)
