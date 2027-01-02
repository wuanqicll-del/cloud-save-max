from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.services.telegram_bot import accounts, browsers, editor, search, settings, shares, sync, tasks
from app.services.telegram_bot.actions import TelegramBotActions
from app.services.telegram_bot.callbacks import parse_callback
from app.services.telegram_bot.client import TelegramBotClient
from app.services.telegram_bot.config import TelegramBotConfig
from app.services.telegram_bot.editor import ACCOUNT_FIELDS, SYNC_FIELDS, TASK_FIELDS
from app.services.telegram_bot.formatters import (
    button,
    home_keyboard,
    home_message,
    keyboard,
    nested_value as _get_nested,
    pagination_row,
    status_message,
    tasks_message,
)
from app.services.telegram_bot.session_store import (
    TelegramSessionData,
    load_session_data,
    reset_session,
    save_session_data,
)


logger = logging.getLogger(__name__)


@dataclass
class TelegramBotHandler:
    client: TelegramBotClient
    config: TelegramBotConfig

    def handle_update(self, update: dict[str, Any]) -> None:
        if isinstance(update.get("message"), dict):
            self._handle_message(update["message"])
            return
        if isinstance(update.get("callback_query"), dict):
            self._handle_callback(update["callback_query"])

    def _actions(self, db: Session) -> TelegramBotActions:
        return TelegramBotActions(db=db)

    def _allowed(self, chat_id: int, user_id: int) -> bool:
        return int(chat_id) == int(self.config.user_id) and int(user_id) == int(self.config.user_id)

    def _send(self, chat_id: int, text: str, *, reply_markup: dict[str, Any] | None = None) -> int | None:
        result = self.client.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)
        message_id = result.get("message_id")
        return int(message_id) if isinstance(message_id, int) else None

    def _send_photo(self, chat_id: int, photo_bytes: bytes, *, caption: str | None = None) -> int | None:
        result = self.client.send_photo(chat_id=chat_id, photo_bytes=photo_bytes, caption=caption)
        message_id = result.get("message_id")
        return int(message_id) if isinstance(message_id, int) else None

    def _edit_or_send(self, chat_id: int, text: str, *, message_id: int | None = None, reply_markup: dict[str, Any] | None = None) -> int | None:
        if message_id:
            try:
                result = self.client.edit_message_text(chat_id=chat_id, message_id=message_id, text=text, reply_markup=reply_markup)
                message_id = result.get("message_id", message_id)
                return int(message_id) if isinstance(message_id, int) else message_id
            except Exception as exc:
                if "message is not modified" in str(exc).lower():
                    return message_id
        return self._send(chat_id, text, reply_markup=reply_markup)

    def _answer_callback(self, callback_query_id: str, text: str | None = None) -> None:
        try:
            self.client.answer_callback_query(callback_query_id=callback_query_id, text=text)
        except Exception:
            pass

    def _show_home(self, db: Session, chat_id: int, *, message_id: int | None = None) -> None:
        mid = self._edit_or_send(chat_id, home_message(), message_id=message_id, reply_markup=home_keyboard())
        save_session_data(db, chat_id=chat_id, user_id=self.config.user_id, scene="home", step="idle", context={}, last_message_id=mid)
        db.commit()

    def _show_tasks(self, db: Session, chat_id: int, *, page: int = 1, message_id: int | None = None) -> None:
        effective_task_type = "drama"
        payload = self._actions(db).list_tasks(page=page, task_type=effective_task_type)
        rows = [[button(f"#{item['id']} {item['taskname'][:20]}", "tsk", "detail", item["id"])] for item in payload["items"]]
        rows.append([button("➕ 新建任务", "tsk", "new"), button("🏠 首页", "home")])
        rows.append(pagination_row("tsk:list", payload["page"], payload["total"], payload["page_size"], effective_task_type))
        mid = self._edit_or_send(chat_id, tasks_message(payload, title="追剧任务"), message_id=message_id, reply_markup=keyboard(rows))
        save_session_data(
            db,
            chat_id=chat_id,
            user_id=self.config.user_id,
            scene="tasks",
            step="idle",
            context={"page": page, "task_type": effective_task_type},
            last_message_id=mid,
        )
        db.commit()

    def _show_status(self, db: Session, chat_id: int, *, message_id: int | None = None) -> None:
        summary = self._actions(db).build_status_summary()
        mid = self._edit_or_send(chat_id, status_message(summary), message_id=message_id, reply_markup=keyboard([[button("🏠 首页", "home")]]))
        save_session_data(db, chat_id=chat_id, user_id=self.config.user_id, scene="status", step="idle", context={}, last_message_id=mid)
        db.commit()

    def _show_search_prompt(self, db: Session, chat_id: int, *, replace_task_id: int | None = None, message_id: int | None = None) -> None:
        current = load_session_data(db, chat_id=chat_id, user_id=self.config.user_id)
        current_ctx = dict(current.context or {})
        text = "请输入搜索关键字。" if replace_task_id is None else f"请输入要为任务 #{replace_task_id} 搜索的新资源关键字。"
        if int(current_ctx.get("tmdb_id") or 0) > 0 and str(current_ctx.get("tmdb_media_type") or "").strip():
            text += f"\n\n当前已绑定 TMDB: {current_ctx.get('tmdb_media_type')} #{current_ctx.get('tmdb_id')}，输入后会优先按该 TMDB 标准标题搜索资源。"
        mid = self._edit_or_send(
            chat_id,
            text,
            message_id=message_id,
            reply_markup=keyboard([[button("⬅️ 返回", "back"), button("✖️ 取消", "cancel")], [button("🏠 首页", "home")]]),
        )
        save_session_data(
            db,
            chat_id=chat_id,
            user_id=self.config.user_id,
            scene="search",
            step="await_keyword",
            context={
                "replace_task_id": replace_task_id or 0,
                "page": int(current_ctx.get("page") or 1),
                "task_type": str(current_ctx.get("task_type") or ""),
                "tmdb_id": int(current_ctx.get("tmdb_id") or 0),
                "tmdb_media_type": str(current_ctx.get("tmdb_media_type") or ""),
                "tmdb_title": str(current_ctx.get("tmdb_title") or ""),
            },
            last_message_id=mid,
        )
        db.commit()

    def _show_back_cancel_home(self, chat_id: int, text: str, *, message_id: int | None = None) -> None:
        self._edit_or_send(
            chat_id,
            text,
            message_id=message_id,
            reply_markup=keyboard(
                [
                    [button("⬅️ 返回", "back"), button("✖️ 取消", "cancel")],
                    [button("🏠 首页", "home")],
                ]
            ),
        )

    def _handle_message(self, message: dict[str, Any]) -> None:
        chat_id = int(((message.get("chat") or {}).get("id")) or 0)
        user_id = int(((message.get("from") or {}).get("id")) or 0)
        if not self._allowed(chat_id, user_id):
            return
        text = str(message.get("text") or "").strip()
        with SessionLocal() as db:
            session = load_session_data(db, chat_id=chat_id, user_id=user_id)
            if text.startswith("/"):
                self._handle_command(db, chat_id, text, session.last_message_id)
                return
            if session.step == "await_keyword":
                search.handle_keyword(self, db, chat_id, text, session)
                return
            if session.step == "await_field_input":
                self._handle_field_input(db, chat_id, user_id, text, session)
                return
            if session.step == "await_auth_code":
                accounts.handle_auth_code_input(self, db, chat_id, text, session)
                return
            if session.step == "await_task_tmdb_keyword":
                search.handle_binding_keyword(self, db, chat_id, text, session)
                return
            if not shares.apply_share_text(self, db, chat_id, text, session):
                self._show_home(db, chat_id, message_id=session.last_message_id)

    def _handle_command(self, db: Session, chat_id: int, text: str, message_id: int | None) -> None:
        cmd = text.split()[0].lower()
        if cmd in {"/start", "/help", "/menu"}:
            self._show_home(db, chat_id, message_id=message_id)
        elif cmd in {"/tasks", "/sync", "/accounts", "/search", "/settings", "/status"}:
            self._dispatch_menu(db, chat_id, message_id, cmd[1:])
        elif cmd == "/cancel":
            reset_session(db, chat_id=chat_id, user_id=self.config.user_id, preserve_message_id=False)
            db.commit()
            self._show_home(db, chat_id, message_id=None)
        else:
            self._send(chat_id, "未知命令，可使用 /menu 返回主菜单。")

    def _handle_callback(self, callback_query: dict[str, Any]) -> None:
        data = str(callback_query.get("data") or "")
        parts = parse_callback(data)
        callback_id = str(callback_query.get("id") or "")
        message = callback_query.get("message") or {}
        chat_id = int(((message.get("chat") or {}).get("id")) or 0)
        message_id = int(message.get("message_id") or 0)
        user_id = int(((callback_query.get("from") or {}).get("id")) or 0)
        if not self._allowed(chat_id, user_id):
            self._answer_callback(callback_id, "无权限")
            return
        with SessionLocal() as db:
            try:
                self._dispatch_callback(db, chat_id, message_id, parts)
                self._answer_callback(callback_id)
            except Exception as exc:
                logger.exception("telegram callback failed parts=%s", parts)
                self._answer_callback(callback_id, str(exc)[:100])
                self._send(chat_id, f"处理失败: {exc}")

    def _dispatch_callback(self, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
        if not parts:
            self._show_home(db, chat_id, message_id=message_id)
            return
        head = parts[0]
        if head == "home":
            self._show_home(db, chat_id, message_id=message_id)
            return
        if head == "cancel":
            reset_session(db, chat_id=chat_id, user_id=self.config.user_id, preserve_message_id=False)
            db.commit()
            self._show_home(db, chat_id, message_id=message_id)
            return
        if head == "back":
            self._dispatch_back(db, chat_id, message_id)
            return
        if head == "menu":
            self._dispatch_menu(db, chat_id, message_id, parts[1] if len(parts) > 1 else "home")
            return
        routes = {
            "tsk": tasks.dispatch_task,
            "syn": sync.dispatch_sync,
            "acc": accounts.dispatch_account,
            "cfg": settings.dispatch_settings,
            "sea": search.dispatch_search_results,
            "tm": search.dispatch_tmdb_results,
            "brw": browsers.dispatch_browser,
            "msel": sync.dispatch_multi_select,
            "auth": accounts.dispatch_auth,
            "asel": tasks.dispatch_task_account_selector,
            "rsel": tasks.dispatch_task_magic_rule_selector,
            "shr": shares.dispatch_share_picker,
        }
        if head in routes:
            routes[head](self, db, chat_id, message_id, parts[1:])
        elif head == "confirm":
            self._dispatch_confirm(db, chat_id, message_id, parts[1:])
        else:
            self._show_home(db, chat_id, message_id=message_id)

    def _dispatch_menu(self, db: Session, chat_id: int, message_id: int | None, target: str) -> None:
        if target == "tasks":
            self._show_tasks(db, chat_id, page=1, message_id=message_id)
        elif target == "sync":
            sync.show_sync_tasks(self, db, chat_id, page=1, message_id=message_id)
        elif target == "accounts":
            accounts.show_accounts(self, db, chat_id, page=1, message_id=message_id)
        elif target == "search":
            self._show_search_prompt(db, chat_id, message_id=message_id)
        elif target == "settings":
            settings.show_settings_menu(self, db, chat_id, message_id=message_id)
        elif target == "status":
            self._show_status(db, chat_id, message_id=message_id)
        else:
            self._show_home(db, chat_id, message_id=message_id)

    def _dispatch_confirm(self, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
        session = load_session_data(db, chat_id=chat_id, user_id=self.config.user_id)
        ctx = dict(session.context or {})
        action = parts[0] if parts else ""
        target_id = int(parts[1]) if len(parts) > 1 else 0
        if action == "taskdel":
            self._actions(db).delete_task(target_id)
            self._show_tasks(db, chat_id, page=int(ctx.get("page") or 1), message_id=message_id)
        elif action == "syncdel":
            self._actions(db).delete_sync_task(target_id)
            sync.show_sync_tasks(self, db, chat_id, page=int(ctx.get("page") or 1), message_id=message_id)

    def _dispatch_back(self, db: Session, chat_id: int, message_id: int) -> None:
        session = load_session_data(db, chat_id=chat_id, user_id=self.config.user_id)
        ctx = dict(session.context or {})
        step = str(session.step or "")
        scene = str(session.scene or "")
        if step == "await_field_input":
            kind = str(ctx.get("kind") or "")
            ctx.pop("field", None)
            if kind == "settings":
                save_session_data(
                    db,
                    chat_id=chat_id,
                    user_id=self.config.user_id,
                    scene="settings_domain",
                    step="idle",
                    context={"domain": str(ctx.get("domain") or ""), "page": int(ctx.get("page") or 1)},
                    last_message_id=message_id,
                )
                db.commit()
                settings.show_setting_domain(self, db, chat_id, str(ctx.get("domain") or ""), page=int(ctx.get("page") or 1), message_id=message_id)
                return
            if kind in {"task", "sync", "account"}:
                editor.return_to_editor(self, db, chat_id, message_id, kind=kind, ctx=ctx)
                return
        if step == "await_keyword" and scene == "search":
            replace_task_id = int(ctx.get("replace_task_id") or 0) or None
            if replace_task_id:
                save_session_data(db, chat_id=chat_id, user_id=self.config.user_id, scene="task_detail", step="idle", context=ctx, last_message_id=message_id)
                db.commit()
                tasks.show_task_detail(
                    self,
                    db,
                    chat_id,
                    replace_task_id,
                    message_id=message_id,
                    back_page=int(ctx.get("page") or 1),
                    task_type=str(ctx.get("task_type") or "") or None,
                )
                return
            reset_session(db, chat_id=chat_id, user_id=self.config.user_id, preserve_message_id=False)
            db.commit()
            self._show_home(db, chat_id, message_id=message_id)
            return
        if step == "await_auth_code":
            auth_session_id = str(ctx.get("auth_session_id") or "")
            if auth_session_id:
                info = self._actions(db).get_account_auth_status(auth_session_id)
                accounts.show_account_auth(self, db, chat_id, info, message_id=message_id, back_page=int(ctx.get("page") or 1))
                return
        if step == "await_task_tmdb_keyword":
            editor.return_to_editor(self, db, chat_id, message_id, kind="task", ctx=ctx)
            return
        self._show_home(db, chat_id, message_id=message_id)

    def _handle_editor_field_click(
        self,
        db: Session,
        chat_id: int,
        message_id: int,
        *,
        kind: str,
        fields: list[dict[str, Any]],
        target_id: int | None,
        field: str,
    ) -> None:
        session = load_session_data(db, chat_id=chat_id, user_id=self.config.user_id)
        ctx = dict(session.context or {})
        if kind == "task" and field == "account_name":
            tasks.show_task_account_selector(self, db, chat_id, message_id=message_id)
            return
        if kind == "task" and field == "savepath":
            browsers.show_task_drive_browser(self, db, chat_id, message_id=message_id)
            return
        if kind == "task" and field == "__share_folder__":
            browsers.show_task_share_browser(self, db, chat_id, message_id=message_id)
            return
        if kind == "task" and field == "__magic_rule__":
            tasks.show_task_magic_rule_selector(self, db, chat_id, message_id=message_id)
            return
        if kind == "task" and field == "__tmdb_bind__":
            search.show_task_tmdb_prompt(self, db, chat_id, message_id=message_id)
            return
        if kind == "task" and field == "sync_task_uids":
            sync.show_links(self, db, chat_id, mode="sync", message_id=message_id)
            return
        if kind == "sync" and field == "drama_task_uids":
            sync.show_links(self, db, chat_id, mode="drama", message_id=message_id)
            return
        if kind == "sync" and field in {"source.path", "target.path"}:
            browsers.show_sync_path_browser(self, db, chat_id, field=field, message_id=message_id)
            return
        editor.edit_value(self, db, chat_id, message_id, ctx=ctx, kind=kind, fields=fields, target_id=target_id, field=field)

    def _handle_editor_save(self, db: Session, chat_id: int, message_id: int, *, kind: str, fields: list[dict[str, Any]], target_id: int | None) -> None:
        session = load_session_data(db, chat_id=chat_id, user_id=self.config.user_id)
        ctx = dict(session.context or {})
        draft = dict(ctx.get("draft") or {})
        if kind == "task":
            editor.set_nested(draft, "task_type", "drama")
        payload = editor.collapse_payload(fields, draft)
        actions = self._actions(db)
        if kind == "task":
            item = actions.save_task(task_id=target_id, payload=payload)
            tasks.show_task_detail(
                self,
                db,
                chat_id,
                int(item["id"]),
                message_id=message_id,
                back_page=int(ctx.get("page") or 1),
                task_type=str(ctx.get("task_type") or "") or None,
            )
            return
        if kind == "sync":
            item = actions.save_sync_task(sync_task_id=target_id, payload=payload)
            sync.show_sync_detail(self, db, chat_id, int(item["id"]), message_id=message_id, back_page=int(ctx.get("page") or 1))
            return
        if kind == "account":
            item = actions.save_account(account_id=target_id, payload=payload)
            accounts.show_account_detail(self, db, chat_id, int(item["id"]), message_id=message_id, back_page=int(ctx.get("page") or 1))
            return

    def _handle_field_input(self, db: Session, chat_id: int, user_id: int, text: str, session: TelegramSessionData) -> None:
        ctx = dict(session.context or {})
        field = str(ctx.get("field") or "")
        kind = str(ctx.get("kind") or "")
        if kind == "settings":
            settings.handle_settings_input(self, db, chat_id, text, session)
            return
        if kind == "auth":
            accounts.handle_auth_code_input(self, db, chat_id, text, session)
            return
        target_id = int(ctx.get("target_id") or 0) or None
        draft = dict(ctx.get("draft") or {})
        fields = TASK_FIELDS if kind == "task" else SYNC_FIELDS if kind == "sync" else ACCOUNT_FIELDS
        meta = editor.field_meta(fields, field)
        try:
            value = editor.parse_scalar(text, meta["type"])
        except Exception as exc:
            self._send(chat_id, f"输入无效: {exc}")
            return
        editor.set_nested(draft, field, value)
        if kind == "task" and field == "shareurl":
            draft, _message = shares.apply_task_share_autofill(self, db, draft)
            editor.clear_share_browser(ctx)
        if kind == "task" and field in {"pattern", "replace"}:
            if str(_get_nested(draft, "__magic_rule_key__") or "").strip():
                editor.set_nested(draft, "__magic_rule_key__", "")
                editor.set_nested(draft, "__magic_rule_label__", "已手动修改")
        ctx["draft"] = draft
        ctx.pop("field", None)
        save_session_data(db, chat_id=chat_id, user_id=user_id, step="idle", context=ctx)
        db.commit()
        editor.start_editor(
            self,
            db,
            chat_id,
            kind=kind,
            title=editor.editor_title(kind, target_id),
            fields=fields,
            draft=draft,
            target_id=target_id,
            message_id=session.last_message_id,
            extras={k: v for k, v in ctx.items() if k != "draft"},
        )

    def _run_async(self, chat_id: int, message_id: int, pending_text: str, job, success_title: str) -> None:
        self._edit_or_send(chat_id, pending_text, message_id=message_id, reply_markup=keyboard([[button("🏠 首页", "home")]]))

        def worker() -> None:
            with SessionLocal() as db:
                try:
                    result = job(db)
                    lines = [success_title, str(result)]
                except Exception as exc:
                    lines = [f"{success_title}失败", str(exc)]
                self._send(chat_id, "\n".join(lines), reply_markup=keyboard([[button("🏠 首页", "home")]]))

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
