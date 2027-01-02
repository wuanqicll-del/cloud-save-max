from __future__ import annotations

import base64
import logging
from typing import Any, TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models.drive_account import DriveAccount
from app.services.drives import authentication
from app.services.drives.auth_sessions import DriveAccountAuthSession
from app.services.drives.accounts import (
    create_drive_account,
    get_drive_account,
    list_drive_accounts,
    probe_drive_account,
    refresh_drive_account_profiles,
    serialize_drive_account,
    set_default_drive_account,
    set_drive_account_enabled,
    sign_in_drive_account,
    supported_drive_types,
    update_drive_account,
)
from app.services.telegram_bot import editor
from app.services.telegram_bot.formatters import (
    account_detail_keyboard,
    account_detail_message,
    accounts_message,
    button,
    keyboard,
    pagination_row,
)
from app.services.telegram_bot.session_store import (
    TelegramSessionData,
    load_json_object as _loads,
    load_session_data,
    save_session_data,
)

if TYPE_CHECKING:
    from app.services.telegram_bot.handlers import TelegramBotHandler


logger = logging.getLogger(__name__)


class AccountActions:
    db: Session

    def list_accounts(self, *, page: int = 1, page_size: int = 8) -> dict[str, Any]:
        page = max(1, int(page or 1))
        items = list_drive_accounts(self.db)
        total = len(items)
        start = (page - 1) * page_size
        sliced = [serialize_drive_account(x) for x in items[start : start + page_size]]
        return {"items": sliced, "total": total, "page": page, "page_size": page_size}

    def get_account_detail(self, account_id: int) -> dict[str, Any]:
        return serialize_drive_account(get_drive_account(self.db, int(account_id)))

    def set_account_default(self, account_id: int) -> dict[str, Any]:
        account = set_default_drive_account(self.db, int(account_id))
        self.db.commit()
        self.db.refresh(account)
        return serialize_drive_account(account)

    def toggle_account(self, account_id: int) -> dict[str, Any]:
        account = get_drive_account(self.db, int(account_id))
        if bool(account.enabled):
            account = set_drive_account_enabled(self.db, int(account_id), False)
        else:
            account = probe_drive_account(self.db, int(account_id))
            if getattr(account, "runtime_status", None) == "active":
                account.enabled = True
        self.db.commit()
        self.db.refresh(account)
        return serialize_drive_account(account)

    def probe_account(self, account_id: int) -> dict[str, Any]:
        account = probe_drive_account(self.db, int(account_id))
        self.db.commit()
        self.db.refresh(account)
        return serialize_drive_account(account)

    def sign_in_account(self, account_id: int) -> dict[str, Any]:
        result = sign_in_drive_account(self.db, int(account_id))
        self.db.commit()
        return result

    def refresh_accounts(self) -> list[dict[str, Any]]:
        items = refresh_drive_account_profiles(self.db)
        self.db.commit()
        for item in items:
            self.db.refresh(item)
        return [serialize_drive_account(x) for x in items]

    def save_account(self, *, account_id: int | None = None, payload: dict[str, Any]) -> dict[str, Any]:
        data = dict(payload or {})
        if account_id is None:
            account = create_drive_account(self.db, **data)
        else:
            account = update_drive_account(self.db, int(account_id), **data)
        self.db.commit()
        self.db.refresh(account)
        return serialize_drive_account(account)

    def get_drive_types(self) -> list[dict[str, Any]]:
        return supported_drive_types()

    def list_account_names(self) -> list[str]:
        rows = (
            self.db.execute(select(DriveAccount.name).where(DriveAccount.enabled.is_(True)).order_by(DriveAccount.is_default.desc(), DriveAccount.id.asc()))
            .scalars()
            .all()
        )
        return [str(x) for x in rows if x]

    def start_account_auth(self, account_id: int) -> dict[str, Any]:
        account = get_drive_account(self.db, int(account_id))
        if str(account.drive_type or "") == "aliyun":
            return authentication.start_qrcode(account).status()
        try:
            probe_drive_account(self.db, int(account_id))
            self.db.commit()
        except ApiError as exc:
            if exc.code == "DRIVE_ACCOUNT_AUTH_REQUIRED":
                detail = _loads(exc.detail)
                detail["message"] = exc.message
                return detail
            raise
        self.db.refresh(account)
        return {"account_id": int(account.id), "drive_type": str(account.drive_type or ""), "method": "done", "account": serialize_drive_account(account)}

    def get_account_auth_status(self, session_id: str) -> dict[str, Any]:
        return authentication.require_session(session_id).status()

    def _finish_account_auth(self, account: DriveAccount) -> dict[str, Any]:
        self.db.commit()
        self.db.refresh(account)
        return {"done": True, "account": serialize_drive_account(account)}

    def poll_account_auth_qrcode(self, session_id: str) -> dict[str, Any]:
        result = authentication.poll_qrcode(self.db, session_id)
        if isinstance(result, DriveAccountAuthSession):
            self.db.commit()
            return {"done": False, **result.status()}
        return self._finish_account_auth(result)

    def send_account_auth_sms(self, session_id: str) -> dict[str, Any]:
        _, result = authentication.send_sms(session_id)
        self.db.commit()
        return result if isinstance(result, dict) else {"ok": True, "message": str(result)}

    def submit_account_auth_code(self, session_id: str, code: str) -> dict[str, Any]:
        result = authentication.submit_code(self.db, session_id, code)
        if isinstance(result, DriveAccountAuthSession):
            return {"done": False, **result.status()}
        return self._finish_account_auth(result)


def show_accounts(bot: TelegramBotHandler, db: Session, chat_id: int, *, page: int = 1, message_id: int | None = None) -> None:
    payload = bot._actions(db).list_accounts(page=page)
    rows = [[button(f"#{item['id']} {item['name'][:20]}", "acc", "detail", item["id"])] for item in payload["items"]]
    rows.append([button("➕ 新建账号", "acc", "new"), button("🔄 刷新资料", "acc", "refresh")])
    rows.append(pagination_row("acc:list", payload["page"], payload["total"], payload["page_size"]))
    mid = bot._edit_or_send(chat_id, accounts_message(payload), message_id=message_id, reply_markup=keyboard(rows))
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, scene="accounts", step="idle", context={"page": page}, last_message_id=mid)
    db.commit()


def show_account_detail(bot: TelegramBotHandler, db: Session, chat_id: int, account_id: int, *, message_id: int | None = None, back_page: int = 1) -> None:
    item = bot._actions(db).get_account_detail(account_id)
    mid = bot._edit_or_send(
        chat_id,
        account_detail_message(item),
        message_id=message_id,
        reply_markup=account_detail_keyboard(account_id, bool(item.get("enabled")), bool(item.get("is_default")), back_page=back_page),
    )
    save_session_data(
        db,
        chat_id=chat_id,
        user_id=bot.config.user_id,
        scene="account_detail",
        step="idle",
        context={"account_id": account_id, "page": back_page},
        last_message_id=mid,
    )
    db.commit()


def dispatch_account(bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    action = parts[0] if parts else "list"
    if action == "list":
        page = int(parts[1]) if len(parts) > 1 and str(parts[1]).isdigit() else 1
        show_accounts(bot, db, chat_id, page=page, message_id=message_id)
    elif action == "detail":
        show_account_detail(bot, db, chat_id, int(parts[1]), message_id=message_id, back_page=int(ctx.get("page") or 1))
    elif action == "default":
        item = bot._actions(db).set_account_default(int(parts[1]))
        show_account_detail(bot, db, chat_id, int(item["id"]), message_id=message_id, back_page=int(ctx.get("page") or 1))
    elif action == "toggle":
        item = bot._actions(db).toggle_account(int(parts[1]))
        show_account_detail(bot, db, chat_id, int(item["id"]), message_id=message_id, back_page=int(ctx.get("page") or 1))
    elif action == "probe":
        item = bot._actions(db).probe_account(int(parts[1]))
        show_account_detail(bot, db, chat_id, int(item["id"]), message_id=message_id, back_page=int(ctx.get("page") or 1))
    elif action == "signin":
        account_id = int(parts[1])
        result = bot._actions(db).sign_in_account(account_id)
        lines = [f"账号 #{account_id} 签到结果", str(result)]
        bot._edit_or_send(chat_id, "\n".join(lines), message_id=message_id, reply_markup=keyboard([[button("👤 返回账号详情", "acc", "detail", account_id)], [button("🏠 首页", "home")]]))
    elif action == "auth":
        account_id = int(parts[1])
        payload = bot._actions(db).start_account_auth(account_id)
        if payload.get("method") == "done":
            show_account_detail(bot, db, chat_id, account_id, message_id=message_id, back_page=int(ctx.get("page") or 1))
        else:
            show_account_auth(bot, db, chat_id, payload, message_id=message_id, back_page=int(ctx.get("page") or 1))
    elif action == "refresh":
        items = bot._actions(db).refresh_accounts()
        bot._edit_or_send(chat_id, f"已刷新 {len(items)} 个账号资料", message_id=message_id, reply_markup=keyboard([[button("👥 返回账号列表", "acc", "list", 1)], [button("🏠 首页", "home")]]))
    elif action in {"edit", "new", "field", "save"}:
        editor.dispatch_editor(bot, db, chat_id, message_id, parts, kind="account", ctx=ctx)


def show_account_auth(bot: TelegramBotHandler, db: Session, chat_id: int, auth_payload: dict[str, Any], *, message_id: int | None = None, back_page: int = 1) -> None:
    account_id = int(auth_payload.get("account_id") or 0)
    method = str(auth_payload.get("method") or "")
    payload = auth_payload.get("payload") or {}
    rows: list[list[dict[str, str]]] = []
    lines = [f"账号 #{account_id} 认证", f"方式: {method or '-'}"]
    if method == "qrcode":
        lines.append(f"二维码链接: {payload.get('qrcode_url') or '-'}")
        lines.append(f"状态: {payload.get('status') or 'NEW'}")
        if payload.get("message"):
            lines.append(f"说明: {payload.get('message')}")
        rows.append([button("🔄 轮询状态", "auth", "poll"), button("🔁 重新开始", "auth", "restart")])
    elif method == "sms":
        lines.append(f"手机号: {payload.get('mobile') or '-'}")
        if payload.get("show_name"):
            lines.append(f"账号: {payload.get('show_name')}")
        rows.append([button("📨 发送短信", "auth", "smssend"), button("🔢 输入验证码", "auth", "input")])
    elif method == "captcha":
        lines.append("已发送验证码图片，请直接回复验证码。")
        rows.append([button("🔢 输入验证码", "auth", "input"), button("🔁 重新开始", "auth", "restart")])
        image_base64 = str(payload.get("image_base64") or "")
        if image_base64:
            try:
                bot._send_photo(chat_id, base64.b64decode(image_base64), caption="cloud189 图形验证码")
            except Exception:
                logger.exception("telegram captcha image send failed")
    elif method == "done":
        lines.append("认证已完成，账号状态已更新。")
    else:
        lines.append(str(auth_payload.get("message") or "当前账号无需额外认证"))
    rows.append([button("👤 返回账号详情", "acc", "detail", account_id), button("🏠 首页", "home")])
    mid = bot._edit_or_send(chat_id, "\n".join(lines), message_id=message_id, reply_markup=keyboard(rows))
    save_session_data(
        db,
        chat_id=chat_id,
        user_id=bot.config.user_id,
        scene="account_auth",
        step="idle",
        context={"account_id": account_id, "auth_session_id": auth_payload.get("session_id") or "", "auth_method": method, "page": back_page},
        last_message_id=mid,
    )
    db.commit()


def dispatch_auth(bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    account_id = int(ctx.get("account_id") or 0)
    auth_session_id = str(ctx.get("auth_session_id") or "")
    page = int(ctx.get("page") or 1)
    action = parts[0] if parts else "status"
    if action == "restart":
        payload = bot._actions(db).start_account_auth(account_id)
        show_account_auth(bot, db, chat_id, payload, message_id=message_id, back_page=page)
        return
    if not auth_session_id:
        raise ValueError("认证会话已失效")
    if action == "poll":
        result = bot._actions(db).poll_account_auth_qrcode(auth_session_id)
        if result.get("done"):
            show_account_detail(bot, db, chat_id, int(result["account"]["id"]), message_id=message_id, back_page=page)
        else:
            show_account_auth(bot, db, chat_id, result, message_id=message_id, back_page=page)
        return
    if action == "smssend":
        result = bot._actions(db).send_account_auth_sms(auth_session_id)
        info = bot._actions(db).get_account_auth_status(auth_session_id)
        info["payload"] = {**dict(info.get("payload") or {}), "message": str(result.get("message") or "短信已发送")}
        show_account_auth(bot, db, chat_id, info, message_id=message_id, back_page=page)
        return
    if action == "input":
        save_session_data(
            db,
            chat_id=chat_id,
            user_id=bot.config.user_id,
            scene="account_auth_input",
            step="await_auth_code",
            context=ctx,
            last_message_id=message_id,
        )
        db.commit()
        bot._show_back_cancel_home(chat_id, "请输入认证验证码。", message_id=message_id)
        return


def handle_auth_code_input(bot: TelegramBotHandler, db: Session, chat_id: int, text: str, session: TelegramSessionData) -> None:
    ctx = dict(session.context or {})
    auth_session_id = str(ctx.get("auth_session_id") or "")
    if not auth_session_id:
        raise ValueError("认证会话已失效")
    result = bot._actions(db).submit_account_auth_code(auth_session_id, text)
    if result.get("done"):
        show_account_detail(bot, db, chat_id, int(result["account"]["id"]), message_id=session.last_message_id, back_page=int(ctx.get("page") or 1))
        return
    show_account_auth(bot, db, chat_id, result, message_id=session.last_message_id, back_page=int(ctx.get("page") or 1))
