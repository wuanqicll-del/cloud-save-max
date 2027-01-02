from __future__ import annotations

from typing import Any, TYPE_CHECKING

from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.services.telegram_bot import editor
from app.services.telegram_bot.formatters import (
    button,
    keyboard,
    pagination_row,
    sync_detail_keyboard,
    sync_detail_message,
    sync_tasks_message,
)
from app.services.telegram_bot.session_store import load_session_data, save_session_data

if TYPE_CHECKING:
    from app.services.telegram_bot.handlers import TelegramBotHandler


def show_sync_tasks(bot: TelegramBotHandler, db: Session, chat_id: int, *, page: int = 1, message_id: int | None = None) -> None:
    payload = bot._actions(db).list_sync_tasks(page=page)
    rows = [[button(f"#{item['id']} {item['name'][:20]}", "syn", "detail", item["id"])] for item in payload["items"]]
    rows.append([button("➕ 新建同步", "syn", "new")])
    rows.append(pagination_row("syn:list", payload["page"], payload["total"], payload["page_size"]))
    mid = bot._edit_or_send(chat_id, sync_tasks_message(payload), message_id=message_id, reply_markup=keyboard(rows))
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, scene="sync", step="idle", context={"page": page}, last_message_id=mid)
    db.commit()


def show_sync_detail(bot: TelegramBotHandler, db: Session, chat_id: int, sync_task_id: int, *, message_id: int | None = None, back_page: int = 1) -> None:
    item = bot._actions(db).get_sync_task_detail(sync_task_id)
    mid = bot._edit_or_send(
        chat_id,
        sync_detail_message(item),
        message_id=message_id,
        reply_markup=sync_detail_keyboard(sync_task_id, bool(item.get("enabled")),
                                          execution=item.get('latest_execution'), back_page=back_page),
    )
    save_session_data(
        db,
        chat_id=chat_id,
        user_id=bot.config.user_id,
        scene="sync_detail",
        step="idle",
        context={"sync_task_id": sync_task_id, "page": back_page},
        last_message_id=mid,
    )
    db.commit()


def dispatch_sync(bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    action = parts[0] if parts else "list"
    if action == "list":
        page = int(parts[1]) if len(parts) > 1 and str(parts[1]).isdigit() else 1
        show_sync_tasks(bot, db, chat_id, page=page, message_id=message_id)
    elif action == "detail":
        show_sync_detail(bot, db, chat_id, int(parts[1]), message_id=message_id, back_page=int(ctx.get("page") or 1))
    elif action == "run":
        sync_task_id = int(parts[1])
        bot._run_async(chat_id, message_id, f"同步任务 #{sync_task_id} 执行中...", lambda adb: bot._actions(adb).run_sync_task(sync_task_id), "同步执行完成")
    elif action == "cancel":
        sync_task_id = int(parts[1])
        text = '执行状态已变化，请重新打开详情后确认'
        if len(parts) == 3 and parts[2].isdecimal():
            try:
                result = bot._actions(db).cancel_sync_task(sync_task_id, int(parts[2]))
                if result and result.get('cancel_requested_at'):
                    text = f"已请求取消同步任务 #{sync_task_id}"
            except ApiError as exc:
                if exc.code not in {'SYNC_EXECUTION_NOT_FOUND', 'SYNC_EXECUTION_NOT_RUNNING'}:
                    raise
        bot._edit_or_send(chat_id, text, message_id=message_id, reply_markup=keyboard([[button("🔄 返回同步详情", "syn", "detail", sync_task_id)], [button("🏠 首页", "home")]]))
    elif action == "toggle":
        item = bot._actions(db).toggle_sync_task(int(parts[1]))
        show_sync_detail(bot, db, chat_id, int(item["id"]), message_id=message_id, back_page=int(ctx.get("page") or 1))
    elif action in {"edit", "new", "field", "save"}:
        editor.dispatch_editor(bot, db, chat_id, message_id, parts, kind="sync", ctx=ctx)
    elif action == "execs":
        sync_task_id = int(parts[1])
        rows = bot._actions(db).list_sync_executions(sync_task_id, limit=5)
        lines = [f"同步 #{sync_task_id} 最近执行"]
        for item in rows:
            lines.append(f"#{item.get('id')} {item.get('status')} {item.get('message') or '-'}")
        bot._edit_or_send(chat_id, "\n".join(lines), message_id=message_id, reply_markup=keyboard([[button("🔄 返回同步详情", "syn", "detail", sync_task_id)], [button("🏠 首页", "home")]]))
    elif action == "delete":
        sync_task_id = int(parts[1])
        bot._edit_or_send(chat_id, f"⚠️ 确认删除同步任务 #{sync_task_id} 吗？", message_id=message_id, reply_markup=keyboard([[button("🗑️ 确认删除", "confirm", "syncdel", sync_task_id)], [button("✖️ 取消", "syn", "detail", sync_task_id)]]))


def _link_options(bot: TelegramBotHandler, db: Session, mode: str) -> list[dict[str, Any]]:
    if mode == "sync":
        return bot._actions(db).list_sync_task_options()
    if mode == "drama":
        return bot._actions(db).list_drama_task_options()
    raise ValueError("不支持的多选动作")


def _link_names(mode: str, options: list[dict[str, Any]], selected: list[str]) -> list[str]:
    uid, name = ("uid", "name") if mode == "sync" else ("task_uid", "taskname")
    names = {str(item.get(uid) or ""): str(item.get(name) or item.get(uid) or "") for item in options}
    return [names.get(key, key) for key in selected if key.strip()]


def show_links(
    bot: TelegramBotHandler, db: Session, chat_id: int, *, mode: str, message_id: int | None = None
) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    draft = dict(ctx.get("draft") or {})
    page_key = f"{mode}_selector_page"
    page = max(1, int(ctx.get(page_key) or 1))
    options = _link_options(bot, db, mode)
    selected = [str(x) for x in (draft.get(f"{mode}_task_uids") or []) if str(x).strip()]
    selected_names = _link_names(mode, options, selected)
    draft[f"{mode}_task_names"] = selected_names
    if mode == "sync":
        uid_key, name_key = "uid", "name"
        title, scene = "选择关联同步任务", "task_sync_selector"
    else:
        uid_key, name_key = "task_uid", "taskname"
        title, scene = "选择关联追剧任务", "sync_drama_selector"

    page_size = 8
    total = len(options)
    max_page = max(1, (total + page_size - 1) // page_size)
    page = min(page, max_page)
    start = (page - 1) * page_size
    items = options[start : start + page_size]

    rows: list[list[dict[str, str]]] = []
    for item in items:
        uid = str(item.get(uid_key) or "")
        checked = "✓" if uid in selected else "○"
        status = "" if item.get("enabled") else " [停用]"
        rows.append([button(f"{checked} {item.get(name_key) or uid}{status}", "msel", mode, "toggle", uid)])
    rows.append([button("🧹 清空已选", "msel", mode, "clear"), button("✅ 完成", "msel", mode, "done")])
    rows.append(pagination_row(f"msel:{mode}:list", page, total, page_size))
    rows.append([button("✏️ 返回编辑器", "msel", mode, "done"), button("🏠 首页", "home")])
    lines = [
        title,
        f"已选: {', '.join(selected_names) if selected_names else '-'}",
        f"页码: {page}/{max_page}",
        "点击任务可切换选中状态。",
    ]
    mid = bot._edit_or_send(chat_id, "\n".join(lines), message_id=message_id or session.last_message_id, reply_markup=keyboard(rows))
    save_session_data(
        db,
        chat_id=chat_id,
        user_id=bot.config.user_id,
        scene=scene,
        step="idle",
        context={**ctx, "draft": draft, page_key: page},
        last_message_id=mid,
    )
    db.commit()


def dispatch_multi_select(bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    draft = dict(ctx.get("draft") or {})
    mode = parts[0] if parts else ""
    action = parts[1] if len(parts) > 1 else "list"
    options = _link_options(bot, db, mode)
    value_key = f"{mode}_task_uids"
    display_key = f"{mode}_task_names"
    page_key = f"{mode}_selector_page"
    if action == "list":
        ctx[page_key] = int(parts[2]) if len(parts) > 2 and str(parts[2]).isdigit() else 1
    elif action == "toggle":
        selected = [str(x) for x in (draft.get(value_key) or []) if str(x).strip()]
        uid = str(parts[2] or "") if len(parts) > 2 else ""
        if uid:
            if uid in selected:
                selected = [x for x in selected if x != uid]
            else:
                selected.append(uid)
        draft[value_key] = selected
        draft[display_key] = _link_names(mode, options, selected)
    elif action == "clear":
        draft[value_key] = []
        draft[display_key] = []
    elif action == "done":
        ctx.pop(page_key, None)
        ctx["draft"] = draft
        kind = "task" if mode == "sync" else "sync"
        editor.return_to_editor(bot, db, chat_id, message_id, kind=kind, ctx=ctx)
        return
    else:
        raise ValueError("不支持的多选动作")
    ctx["draft"] = draft
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, context=ctx, last_message_id=message_id)
    db.commit()
    show_links(bot, db, chat_id, mode=mode, message_id=message_id)
