from __future__ import annotations

from typing import Any, TYPE_CHECKING

from sqlalchemy.orm import Session

from app.services.telegram_bot import editor
from app.services.telegram_bot.formatters import (
    button,
    keyboard,
    nested_value as _get_nested,
    pagination_row,
    task_detail_keyboard,
    task_detail_message,
)
from app.services.telegram_bot.session_store import load_session_data, save_session_data

if TYPE_CHECKING:
    from app.services.telegram_bot.handlers import TelegramBotHandler


def _magic_rule_brief(item: dict[str, Any]) -> str:
    key = str(item.get("key") or "").strip()
    label = str(item.get("label") or "").strip()
    return f"{label}（{key}）" if label else key


def show_task_detail(
    bot: TelegramBotHandler,
    db: Session,
    chat_id: int,
    task_id: int,
    *,
    message_id: int | None = None,
    back_page: int = 1,
    task_type: str | None = None,
) -> None:
    item = bot._actions(db).get_task_detail(task_id)
    mid = bot._edit_or_send(
        chat_id,
        task_detail_message(item),
        message_id=message_id,
        reply_markup=task_detail_keyboard(task_id, bool(item.get("enabled")), back_page=back_page, task_type=task_type),
    )
    save_session_data(
        db,
        chat_id=chat_id,
        user_id=bot.config.user_id,
        scene="task_detail",
        step="idle",
        context={"task_id": task_id, "page": back_page, "task_type": task_type or ""},
        last_message_id=mid,
    )
    db.commit()


def dispatch_task(bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    action = parts[0] if parts else "list"
    if action == "list":
        page = next((int(part) for part in parts[1:3] if str(part).isdigit()), 1)
        bot._show_tasks(db, chat_id, page=page, message_id=message_id)
    elif action == "detail":
        back_page = int(ctx.get("page") or 1)
        task_type = str(ctx.get("task_type") or "")
        show_task_detail(bot, db, chat_id, int(parts[1]), message_id=message_id, back_page=back_page, task_type=task_type or None)
    elif action == "run":
        task_id = int(parts[1])
        bot._run_async(chat_id, message_id, f"任务 #{task_id} 执行中...", lambda adb: bot._actions(adb).run_task(task_id), "追剧任务执行结果")
    elif action == "toggle":
        item = bot._actions(db).toggle_task(int(parts[1]))
        show_task_detail(
            bot,
            db,
            chat_id,
            int(item["id"]),
            message_id=message_id,
            back_page=int(ctx.get("page") or 1),
            task_type=str(ctx.get("task_type") or "") or None,
        )
    elif action in {"edit", "new", "field", "save"}:
        editor.dispatch_editor(bot, db, chat_id, message_id, parts, kind="task", ctx=ctx)
    elif action == "search":
        _start_replacement_search(bot, db, chat_id, message_id, int(parts[1]), ctx)
    elif action == "execs":
        task_id = int(parts[1])
        rows = bot._actions(db).list_task_executions(task_id, limit=5)
        lines = [f"任务 #{task_id} 最近执行"]
        for item in rows:
            lines.append(f"#{item.get('id')} {item.get('status')} {item.get('message') or '-'}")
        bot._edit_or_send(chat_id, "\n".join(lines), message_id=message_id, reply_markup=keyboard([[button("📌 返回任务详情", "tsk", "detail", task_id)], [button("🏠 首页", "home")]]))
    elif action == "delete":
        task_id = int(parts[1])
        prompt = f"⚠️ 确认删除任务 #{task_id} 吗？"
        if bot._actions(db).get_task_detail(task_id).get('task_type') == 'drama':
            prompt += "\n将删除执行记录、进度、快照、待清理记录和独占的同步任务、同步记录及 TMDB 缓存。不可撤销。\n共用数据、网盘和本地文件及目录会保留。"
        bot._edit_or_send(chat_id, prompt, message_id=message_id, reply_markup=keyboard([[button("🗑️ 确认删除", "confirm", "taskdel", task_id)], [button("✖️ 取消", "tsk", "detail", task_id)]]))


def _start_replacement_search(
    bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, task_id: int, ctx: dict[str, Any]
) -> None:
    item = bot._actions(db).get_task_detail(task_id)
    bot._show_search_prompt(db, chat_id, replace_task_id=task_id, message_id=message_id)
    save_session_data(
        db,
        chat_id=chat_id,
        user_id=bot.config.user_id,
        scene="search",
        step="await_keyword",
        context={
            "replace_task_id": task_id,
            "page": int(ctx.get("page") or 1),
            "task_type": str(ctx.get("task_type") or ""),
            "tmdb_id": int(item.get("tmdb_id") or 0),
            "tmdb_media_type": str(item.get("tmdb_media_type") or ""),
            "tmdb_title": str(item.get("taskname") or ""),
        },
        last_message_id=message_id,
    )
    db.commit()


def show_task_account_selector(bot: TelegramBotHandler, db: Session, chat_id: int, *, message_id: int | None = None) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    draft = dict(ctx.get("draft") or {})
    current = str(_get_nested(draft, "account_name") or "").strip()
    options = bot._actions(db).list_account_names()
    rows: list[list[dict[str, str]]] = []
    auto_mark = "✓" if not current else "○"
    rows.append([button(f"{auto_mark} 自动", "asel", "pick", "auto")])
    for idx, name in enumerate(options):
        mark = "✓" if current == str(name) else "○"
        rows.append([button(f"{mark} {str(name)}", "asel", "pick", idx)])
    rows.append([button("✏️ 返回编辑器", "asel", "back"), button("🏠 首页", "home")])
    lines = [
        "选择执行账号",
        f"当前: {current or '自动'}",
        "自动模式会按分享链接类型匹配默认可用账号。",
    ]
    mid = bot._edit_or_send(chat_id, "\n".join(lines), message_id=message_id or session.last_message_id, reply_markup=keyboard(rows))
    ctx["account_selector_options"] = options
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, scene="task_account_selector", step="idle", context=ctx, last_message_id=mid)
    db.commit()


def dispatch_task_account_selector(bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    draft = dict(ctx.get("draft") or {})
    options = list(ctx.get("account_selector_options") or [])
    action = parts[0] if parts else "back"
    if action == "pick":
        token = str(parts[1] or "") if len(parts) > 1 else ""
        if token == "auto":
            editor.set_nested(draft, "account_name", "")
        else:
            idx = int(token) if token.isdigit() else -1
            if idx < 0 or idx >= len(options):
                raise ValueError("账号不存在")
            editor.set_nested(draft, "account_name", str(options[idx] or ""))
        ctx["draft"] = draft
    ctx.pop("account_selector_options", None)
    editor.return_to_editor(bot, db, chat_id, message_id, kind="task", ctx=ctx)


def show_task_magic_rule_selector(bot: TelegramBotHandler, db: Session, chat_id: int, *, message_id: int | None = None) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    draft = dict(ctx.get("draft") or {})
    page = max(1, int(ctx.get("magic_rule_page") or 1))
    rules = bot._actions(db).list_magic_regex_rules()
    current_key = str(_get_nested(draft, "__magic_rule_key__") or "").strip()
    page_size = 8
    total = len(rules)
    max_page = max(1, (total + page_size - 1) // page_size)
    page = min(page, max_page)
    start = (page - 1) * page_size
    items = rules[start : start + page_size]
    rows: list[list[dict[str, str]]] = []
    for idx, rule in enumerate(items, start=start):
        mark = "✓" if current_key and current_key == str(rule.get("key") or "") else "○"
        rows.append([button(f"{mark} {_magic_rule_brief(rule)[:28]}", "rsel", "pick", idx)])
    rows.append([button("🧹 清空规则", "rsel", "clear"), button("✏️ 返回编辑器", "rsel", "back")])
    rows.append(pagination_row("rsel:list", page, total, page_size))
    rows.append([button("🏠 首页", "home")])
    lines = [
        "选择内置规则",
        f"当前: {editor.magic_rule_binding_label(draft)}",
        f"页码: {page}/{max_page}",
        "选择后会把默认 pattern / replace 自动填入，之后仍可继续手动修改。",
    ]
    mid = bot._edit_or_send(chat_id, "\n".join(lines), message_id=message_id or session.last_message_id, reply_markup=keyboard(rows))
    ctx["magic_rule_options"] = rules
    ctx["magic_rule_page"] = page
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, scene="task_magic_rule_selector", step="idle", context=ctx, last_message_id=mid)
    db.commit()


def dispatch_task_magic_rule_selector(bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    draft = dict(ctx.get("draft") or {})
    rules = list(ctx.get("magic_rule_options") or bot._actions(db).list_magic_regex_rules())
    action = parts[0] if parts else "back"
    if action == "list":
        page = int(parts[1]) if len(parts) > 1 and str(parts[1]).isdigit() else 1
        ctx["magic_rule_page"] = page
        save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, context=ctx, last_message_id=message_id)
        db.commit()
        show_task_magic_rule_selector(bot, db, chat_id, message_id=message_id)
        return
    if action == "pick":
        idx = int(parts[1]) if len(parts) > 1 and str(parts[1]).isdigit() else -1
        if idx < 0 or idx >= len(rules):
            raise ValueError("内置规则不存在")
        rule = dict(rules[idx] or {})
        editor.set_nested(draft, "pattern", str(rule.get("pattern") or ""))
        editor.set_nested(draft, "replace", str(rule.get("replace") or ""))
        editor.set_nested(draft, "__magic_rule_key__", str(rule.get("key") or ""))
        editor.set_nested(draft, "__magic_rule_label__", _magic_rule_brief(rule))
        ctx["draft"] = draft
    elif action == "clear":
        editor.set_nested(draft, "pattern", "")
        editor.set_nested(draft, "replace", "")
        editor.set_nested(draft, "__magic_rule_key__", "")
        editor.set_nested(draft, "__magic_rule_label__", "")
        ctx["draft"] = draft
    ctx.pop("magic_rule_options", None)
    ctx.pop("magic_rule_page", None)
    editor.return_to_editor(bot, db, chat_id, message_id, kind="task", ctx=ctx)
