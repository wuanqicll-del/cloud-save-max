from __future__ import annotations

import re
from typing import Any, TYPE_CHECKING

from sqlalchemy.orm import Session

from app.services.telegram_bot.formatters import editor_keyboard, editor_message, nested_value as _get_nested
from app.services.telegram_bot.session_store import load_session_data, save_session_data

if TYPE_CHECKING:
    from app.services.telegram_bot.handlers import TelegramBotHandler


TASK_FIELDS: list[dict[str, Any]] = [
    {"key": "task_type", "label": "任务类型", "type": "enum", "options": ["drama"], "default": "drama", "editor": False},
    {"key": "taskname", "label": "任务名称", "type": "str", "default": ""},
    {"key": "shareurl", "label": "分享链接", "type": "str", "default": ""},
    {"key": "__share_folder__", "label": "分享目录", "type": "action", "default": "", "display_key": "__share_folder_label__", "transient": True},
    {"key": "savepath", "label": "保存路径", "type": "str", "default": ""},
    {"key": "account_name", "label": "执行账号", "type": "str", "default": ""},
    {"key": "__magic_rule__", "label": "内置规则", "type": "action", "default": "", "display_key": "__magic_rule_label__", "transient": True},
    {"key": "pattern", "label": "匹配规则", "type": "str", "default": ""},
    {"key": "replace", "label": "替换规则", "type": "str", "default": ""},
    {"key": "__tmdb_bind__", "label": "TMDB 关联", "type": "action", "default": "", "display_key": "__tmdb_label__", "transient": True},
    {"key": "tmdb_id", "label": "TMDB ID", "type": "int", "default": None, "editor": False},
    {"key": "tmdb_media_type", "label": "TMDB 类型", "type": "enum", "options": ["", "tv", "movie"], "default": "", "editor": False},
    {"key": "sync_task_uids", "label": "关联同步任务", "type": "list", "default": [], "display_key": "sync_task_names"},
    {"key": "enabled", "label": "启用任务", "type": "bool", "default": True, "editor": False},
    {"key": "ignore_extension", "label": "忽略扩展名", "type": "bool", "default": False},
]

SYNC_FIELDS: list[dict[str, Any]] = [
    {"key": "name", "label": "同步名称", "type": "str", "default": ""},
    {"key": "enabled", "label": "启用同步", "type": "bool", "default": True, "editor": False},
    {"key": "source.type", "label": "源类型", "type": "enum", "options": ["local", "openlist"], "default": "local"},
    {"key": "source.path", "label": "源路径", "type": "str", "default": ""},
    {"key": "target.type", "label": "目标类型", "type": "enum", "options": ["local", "openlist"], "default": "openlist"},
    {"key": "target.path", "label": "目标路径", "type": "str", "default": ""},
    {"key": "mode", "label": "同步模式", "type": "enum", "options": ["one_way", "two_way"], "default": "one_way"},
    {"key": "strategy.overwrite", "label": "允许覆盖", "type": "bool", "default": False},
    {"key": "strategy.one_way_delete_extras", "label": "单向删除多余文件", "type": "bool", "default": False},
    {"key": "strategy.force_refresh", "label": "强制刷新目录", "type": "bool", "default": False},
    {"key": "strategy.concurrency", "label": "并发数", "type": "int", "default": 4},
    {"key": "strategy.request_interval_seconds", "label": "请求间隔秒数", "type": "float", "default": 0.0},
    {"key": "strategy.openlist_copy_batch_size", "label": "OpenList 批量拷贝数", "type": "int", "default": 200},
    {"key": "drama_task_uids", "label": "关联追剧任务", "type": "list", "default": [], "display_key": "drama_task_names"},
]

ACCOUNT_FIELDS: list[dict[str, Any]] = [
    {"key": "name", "label": "账号名称", "type": "str", "default": ""},
    {"key": "drive_type", "label": "网盘类型", "type": "enum_dynamic", "options_key": "drive_types", "default": ""},
    {"key": "cookie", "label": "Cookie", "type": "str", "default": ""},
    {"key": "config", "label": "配置 JSON", "type": "json", "default": {}},
    {"key": "enabled", "label": "启用账号", "type": "bool", "default": True, "editor": False},
    {"key": "is_default", "label": "默认账号", "type": "bool", "default": False, "editor": False},
    {"key": "capacity_warning_threshold", "label": "容量告警阈值", "type": "int", "default": 85},
]


def field_meta(fields: list[dict[str, Any]], key: str) -> dict[str, Any]:
    for item in fields:
        if item["key"] == key:
            return item
    raise KeyError(key)


def editor_fields(fields: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [x for x in fields if x.get("editor", True) is not False]


def set_nested(target: dict[str, Any], path: str, value: Any) -> None:
    parts = [p for p in str(path).split(".") if p]
    node = target
    for part in parts[:-1]:
        child = node.get(part)
        if not isinstance(child, dict):
            child = {}
            node[part] = child
        node = child
    node[parts[-1]] = value


def flatten_seed(fields: list[dict[str, Any]], source: dict[str, Any] | None = None) -> dict[str, Any]:
    draft: dict[str, Any] = {}
    source = source or {}
    for item in fields:
        value = _get_nested(source, item["key"])
        if value is None:
            value = item.get("default")
        set_nested(draft, item["key"], value)
        display_key = str(item.get("display_key") or "")
        if display_key:
            display_value = _get_nested(source, display_key)
            if display_value is None:
                display_value = []
            set_nested(draft, display_key, display_value)
    return draft


def collapse_payload(fields: list[dict[str, Any]], draft: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for item in fields:
        if item.get("transient"):
            continue
        key = item["key"]
        value = _get_nested(draft, key)
        if item["type"] == "str" and value == "":
            value = None
        if item["type"] == "enum" and value == "":
            value = None
        set_nested(payload, key, value)
    return payload


def parse_scalar(text: str, field_type: str) -> Any:
    raw = str(text or "").strip()
    if field_type == "str":
        return raw
    if field_type == "int":
        if not raw:
            return None
        return int(raw)
    if field_type == "float":
        if not raw:
            return None
        return float(raw)
    if field_type == "bool":
        return raw.lower() in {"1", "true", "yes", "y", "on", "是", "启用"}
    if field_type == "list":
        if not raw:
            return []
        return [x for x in [i.strip() for i in raw.replace("\n", ",").split(",")] if x]
    if field_type == "json":
        if not raw:
            return {}
        import json

        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError("JSON 必须是对象")
        return value
    return raw


def field_prompt(meta: dict[str, Any]) -> str:
    label = str(meta.get("label") or meta.get("key") or "字段")
    field_type = str(meta.get("type") or "str")
    if field_type == "list":
        return f"请输入 {label}，多个值用逗号或换行分隔。留空可清空。"
    if field_type == "json":
        return f"请输入 {label}，内容必须是 JSON 对象。留空可清空。"
    if field_type == "int":
        return f"请输入 {label}，需要是整数。留空可清空。"
    if field_type == "float":
        return f"请输入 {label}，需要是数字。留空可清空。"
    return f"请输入 {label}。留空可清空。"


def editor_title(kind: str, target_id: int | None = None) -> str:
    if kind == "task":
        return f"编辑任务 #{target_id}" if target_id else "新建任务"
    if kind == "sync":
        return f"编辑同步 #{target_id}" if target_id else "新建同步任务"
    return f"编辑账号 #{target_id}" if target_id else "新建账号"


def extract_task_share_fid(shareurl: str) -> str | None:
    raw = str(shareurl or "").strip()
    if not raw:
        return None
    match_query = re.search(r"(?:\?|&)fid=([^&#]+)", raw)
    if match_query:
        fid = str(match_query.group(1) or "").strip()
        if fid and fid not in ("0", "root"):
            return fid
    match_hash = re.search(r"#/list/share/([a-zA-Z0-9]{6,64})", raw)
    if match_hash:
        return str(match_hash.group(1) or "").strip() or None
    match_tail = re.search(r"/([a-fA-F0-9]{32})-?[^/]*$", raw)
    if match_tail:
        return str(match_tail.group(1) or "").strip() or None
    return None


def share_folder_label(shareurl: str, stack: list[dict[str, Any]] | None = None) -> str:
    parts = [str((item or {}).get("name") or "").strip() for item in (stack or []) if str((item or {}).get("name") or "").strip()]
    path = "/" + "/".join(parts) if parts else "/"
    fid = str(((stack or [])[-1] or {}).get("pdir_fid") or "").strip() if stack else str(extract_task_share_fid(shareurl) or "").strip()
    return f"{path} · {fid}" if fid else f"根目录 ({path})"


def tmdb_binding_label(draft: dict[str, Any]) -> str:
    tmdb_id_raw = _get_nested(draft, "tmdb_id")
    media_type = str(_get_nested(draft, "tmdb_media_type") or "").strip()
    try:
        tmdb_id = int(tmdb_id_raw or 0)
    except Exception:
        tmdb_id = 0
    if tmdb_id <= 0 or not media_type:
        return "未绑定"
    title = str(_get_nested(draft, "__tmdb_title__") or "").strip()
    if title:
        return f"{title} [{media_type} #{tmdb_id}]"
    return f"{media_type} #{tmdb_id}"


def magic_rule_binding_label(draft: dict[str, Any]) -> str:
    current = str(_get_nested(draft, "__magic_rule_label__") or "").strip()
    if current:
        return current
    pattern = str(_get_nested(draft, "pattern") or "").strip()
    replace = str(_get_nested(draft, "replace") or "").strip()
    if not pattern and not replace:
        return "未选择"
    if pattern.startswith("$"):
        return pattern
    return "手动填写"


def decorate_task_draft(draft: dict[str, Any], *, ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = dict(draft or {})
    shareurl = str(_get_nested(payload, "shareurl") or "").strip()
    stack = list((ctx or {}).get("share_browse_stack") or [])
    set_nested(payload, "__share_folder_label__", share_folder_label(shareurl, stack))
    set_nested(payload, "__magic_rule_label__", magic_rule_binding_label(payload))
    set_nested(payload, "__tmdb_label__", tmdb_binding_label(payload))
    return payload


def start_editor(
    bot: TelegramBotHandler,
    db: Session,
    chat_id: int,
    *,
    kind: str,
    title: str,
    fields: list[dict[str, Any]],
    draft: dict[str, Any],
    target_id: int | None = None,
    message_id: int | None = None,
    extras: dict[str, Any] | None = None,
) -> None:
    active_fields = editor_fields(fields)
    field_order = [str(x.get("key") or "") for x in active_fields]
    prefix = {"task": "tsk", "sync": "syn", "account": "acc"}[kind]
    if kind == "task":
        draft = decorate_task_draft(draft, ctx=extras)
    mid = bot._edit_or_send(
        chat_id,
        editor_message(title, draft, active_fields),
        message_id=message_id,
        reply_markup=editor_keyboard(prefix, target_id, active_fields, draft),
    )
    context = {"kind": kind, "draft": draft, "target_id": target_id or 0, "field_order": field_order}
    if extras:
        context.update(extras)
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, scene=f"{kind}_editor", step="idle", context=context, last_message_id=mid)
    db.commit()


def resume_editor(bot: TelegramBotHandler, db: Session, chat_id: int, *, kind: str, ctx: dict[str, Any], message_id: int | None = None) -> None:
    draft = dict(ctx.get("draft") or {})
    fields = TASK_FIELDS if kind == "task" else SYNC_FIELDS if kind == "sync" else ACCOUNT_FIELDS
    start_editor(
        bot,
        db,
        chat_id,
        kind=kind,
        title=editor_title(kind, int(ctx.get("target_id") or 0) or None),
        fields=fields,
        draft=draft,
        target_id=int(ctx.get("target_id") or 0) or None,
        message_id=message_id,
        extras={k: v for k, v in ctx.items() if k != "draft"},
    )


def return_to_editor(
    bot: TelegramBotHandler,
    db: Session,
    chat_id: int,
    message_id: int,
    *,
    kind: str,
    ctx: dict[str, Any],
) -> None:
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, scene=f"{kind}_editor", step="idle", context=ctx, last_message_id=message_id)
    db.commit()
    resume_editor(bot, db, chat_id, kind=kind, ctx=ctx, message_id=message_id)


def clear_share_browser(ctx: dict[str, Any]) -> None:
    for key in ("share_root_shareurl", "share_browse_shareurl", "share_browse_stack", "share_dir_items", "share_picker_mode"):
        ctx.pop(key, None)


def dispatch_editor(
    bot: TelegramBotHandler,
    db: Session,
    chat_id: int,
    message_id: int,
    parts: list[str],
    *,
    kind: str,
    ctx: dict[str, Any],
) -> None:
    fields = {"task": TASK_FIELDS, "sync": SYNC_FIELDS, "account": ACCOUNT_FIELDS}[kind]
    action = parts[0]
    if action in {"field", "save"}:
        target_id = None if parts[1] == "new" else int(parts[1])
        session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
        if (session.scene != f'{kind}_editor' or session.step != 'idle' or session.last_message_id != message_id
                or ctx.get('kind') != kind or ctx.get('target_id') != (target_id or 0)):
            bot._send(chat_id, '编辑页面已过期，请重新打开后再操作')
            return
        if action == "field":
            bot._handle_editor_field_click(db, chat_id, message_id, kind=kind, fields=fields, target_id=target_id, field=parts[2])
        else:
            bot._handle_editor_save(db, chat_id, message_id, kind=kind, fields=fields, target_id=target_id)
        return

    target_id = int(parts[1]) if action == "edit" else None
    item = None
    if target_id is not None:
        actions = bot._actions(db)
        if kind == "task":
            item = actions.get_task_detail(target_id)
        elif kind == "sync":
            item = actions.get_sync_task_detail(target_id)
        else:
            item = actions.get_account_detail(target_id)
    draft = flatten_seed(fields, item)
    extras: dict[str, Any] = {}
    title = editor_title(kind, target_id)
    if kind == "account":
        drive_types = [x.get("code") for x in bot._actions(db).get_drive_types()]
        if target_id is None and drive_types:
            set_nested(draft, "drive_type", drive_types[0])
        if target_id is not None:
            title = f"编辑账号 #{target_id}"
        extras["drive_types"] = [x for x in drive_types if x]
    extras["page"] = int(ctx.get("page") or 1)
    if kind == "task":
        extras["task_type"] = str(ctx.get("task_type") or "")
    start_editor(
        bot, db, chat_id, kind=kind, title=title, fields=fields, draft=draft,
        target_id=target_id, message_id=message_id, extras=extras,
    )


def edit_value(
    bot: TelegramBotHandler,
    db: Session,
    chat_id: int,
    message_id: int,
    *,
    ctx: dict[str, Any],
    kind: str,
    fields: list[dict[str, Any]],
    target_id: int | None,
    field: str,
) -> None:
    draft = dict(ctx.get("draft") or {})
    meta = field_meta(fields, field)
    field_type = meta["type"]
    if field_type == "bool":
        current = bool(_get_nested(draft, field))
        set_nested(draft, field, not current)
    elif field_type in {"enum", "enum_dynamic"}:
        options = list(meta.get("options") or [])
        if field_type == "enum_dynamic":
            options = list(ctx.get(str(meta.get("options_key") or "")) or [])
        if not options:
            raise ValueError("没有可用选项")
        current = _get_nested(draft, field)
        try:
            idx = options.index(current)
        except ValueError:
            idx = -1
        set_nested(draft, field, options[(idx + 1) % len(options)])
    else:
        prompt = field_prompt(meta)
        save_session_data(
            db,
            chat_id=chat_id,
            user_id=bot.config.user_id,
            step="await_field_input",
            context={**ctx, "draft": draft, "field": field, "kind": kind, "target_id": target_id or 0},
            last_message_id=message_id,
        )
        db.commit()
        bot._show_back_cancel_home(chat_id, prompt, message_id=message_id)
        return
    ctx["draft"] = draft
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, context=ctx)
    db.commit()
    start_editor(
        bot,
        db,
        chat_id,
        kind=kind,
        title=editor_title(kind, target_id),
        fields=fields,
        draft=draft,
        target_id=target_id,
        message_id=message_id,
        extras={k: v for k, v in ctx.items() if k != "draft"},
    )
