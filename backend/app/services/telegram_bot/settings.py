from __future__ import annotations

from typing import Any, TYPE_CHECKING

from sqlalchemy.orm import Session

from app.extensions.runtime.task_scheduler import task_scheduler_manager
from app.services.drives.probe_schedule import (
    get_or_create_drive_account_probe_scheduler_setting,
    update_drive_account_probe_scheduler_setting,
)
from app.services.notifications import legacy_notify
from app.services.notifications.sender import send_test
from app.services.notifications.settings import (
    get_or_create_notification_setting,
    get_runtime_notification_config,
    update_notification_setting,
)
from app.services.openlist.settings import (
    get_or_create_openlist_setting,
    load_openlist_config,
    update_openlist_setting,
)
from app.services.resource_search import list_sources, save_source
from app.services.drama.schedule import get_or_create_task_scheduler_setting, update_task_scheduler_setting
from app.services.telegram_bot import editor, summaries
from app.services.telegram_bot.formatters import (
    button,
    keyboard,
    setting_domain_keyboard,
    setting_domain_message,
    settings_domains_keyboard,
    settings_domains_message,
)
from app.services.telegram_bot.session_store import (
    TelegramSessionData,
    load_json_object as _loads,
    load_session_data,
    save_session_data,
)
from app.services.tmdb.settings import (
    get_or_create_tmdb_setting,
    get_tmdb_runtime_config,
    load_tmdb_config,
    update_tmdb_setting,
)

if TYPE_CHECKING:
    from app.services.telegram_bot.handlers import TelegramBotHandler


class SettingsActions:
    db: Session

    def list_setting_domains(self) -> list[dict[str, str]]:
        return [
            {"key": "notifications", "label": "通知配置"},
            {"key": "task_scheduler", "label": "任务调度"},
            {"key": "probe_scheduler", "label": "账号探测调度"},
            {"key": "resource_sources", "label": "资源搜索源"},
            {"key": "tmdb", "label": "TMDB"},
            {"key": "openlist", "label": "OpenList"},
        ]

    def get_setting_domain(self, key: str) -> dict[str, Any]:
        if key == "notifications":
            item = get_or_create_notification_setting(self.db)
            current = get_runtime_notification_config(self.db)
            return {
                "key": key,
                "label": "通知配置",
                "values": {**dict(legacy_notify.DEFAULT_PUSH_CONFIG), **current},
                "default_values": dict(legacy_notify.DEFAULT_PUSH_CONFIG),
                "updated_at": summaries.dump_dt(getattr(item, "updated_at", None)),
            }
        if key == "task_scheduler":
            item = get_or_create_task_scheduler_setting(self.db)
            return {"key": key, "label": "任务调度", "values": {"enabled": bool(item.enabled), "crontab": str(item.crontab), "timezone": str(item.timezone)}}
        if key == "probe_scheduler":
            item = get_or_create_drive_account_probe_scheduler_setting(self.db)
            return {
                "key": key,
                "label": "账号探测调度",
                "values": {
                    "enabled": bool(item.enabled),
                    "crontab": str(item.crontab),
                    "timezone": str(item.timezone),
                    "enabled_only": bool(item.enabled_only),
                },
            }
        if key == "resource_sources":
            return {"key": key, "label": "资源搜索源", "values": {"sources": list_sources(self.db)}}
        if key == "tmdb":
            item = get_or_create_tmdb_setting(self.db)
            runtime = get_tmdb_runtime_config(item)
            values = load_tmdb_config(item)
            values["api_key"] = runtime.get("api_key") or ""
            return {"key": key, "label": "TMDB", "values": values}
        if key == "openlist":
            item = get_or_create_openlist_setting(self.db)
            values = load_openlist_config(item)
            values["token"] = str(getattr(item, "token", "") or "")
            return {"key": key, "label": "OpenList", "values": values}
        raise ValueError(f"unsupported setting domain: {key}")

    def update_setting_value(self, domain: str, field: str, value: Any) -> dict[str, Any]:
        if domain in ("task_scheduler", "probe_scheduler"):
            update = (update_task_scheduler_setting if domain == "task_scheduler"
                      else update_drive_account_probe_scheduler_setting)
            setting = update(self.db, **{field: value})
            task_scheduler_manager.commit_setting(self.db, setting)
        elif domain == "resource_sources":
            source_key, _, source_field = field.partition(".")
            save_source(self.db, source_key, {source_field: value})
        else:
            if domain == "notifications":
                current = get_runtime_notification_config(self.db)
                current[str(field)] = value
                update_notification_setting(self.db, config=current)
            elif domain == "tmdb":
                update_tmdb_setting(self.db, payload={field: value})
            elif domain == "openlist":
                update_openlist_setting(self.db, payload={field: value})
            else:
                raise ValueError(f"unsupported setting domain: {domain}")
            self.db.commit()
        return self.get_setting_domain(domain)

    def send_notification_test(self, title: str, content: str, channels: list[str] | None = None) -> list[dict[str, Any]]:
        config = get_runtime_notification_config(self.db)
        return send_test(title, content, config=config, channels=channels)

    def raw_notification_keys(self) -> list[str]:
        item = get_or_create_notification_setting(self.db)
        current = get_runtime_notification_config(self.db)
        saved = _loads(getattr(item, "config_json", None))
        return sorted({*legacy_notify.DEFAULT_PUSH_CONFIG.keys(), *saved.keys(), *current.keys()})


SETTING_FIELD_MAP: dict[str, dict[str, dict[str, Any]]] = {
    "task_scheduler": {
        "enabled": {"label": "启用任务调度", "type": "bool"},
        "crontab": {"label": "Cron 表达式", "type": "str"},
        "timezone": {"label": "时区", "type": "str"},
    },
    "probe_scheduler": {
        "enabled": {"label": "启用账号探测", "type": "bool"},
        "crontab": {"label": "Cron 表达式", "type": "str"},
        "timezone": {"label": "时区", "type": "str"},
        "enabled_only": {"label": "仅探测启用账号", "type": "bool"},
    },
    "tmdb": {
        "api_key": {"label": "TMDB API Key", "type": "str"},
        "has_api_key": {"label": "已配置 API Key", "type": "bool", "editor": False},
        "language": {"label": "元数据语言", "type": "str"},
        "poster_language": {"label": "海报语言", "type": "str"},
    },
    "openlist": {
        "url": {"label": "OpenList 地址", "type": "str"},
        "token": {"label": "访问令牌", "type": "str"},
        "has_token": {"label": "已配置访问令牌", "type": "bool", "editor": False},
    },
}

RESOURCE_SOURCE_FIELD_MAP: dict[str, dict[str, dict[str, Any]]] = {
    "enabled": {"label": "启用", "type": "bool"},
    "server": {"label": "服务地址", "type": "str"},
    "username": {"label": "用户名", "type": "str"},
    "password": {"label": "密码", "type": "str"},
    "token": {"label": "访问令牌", "type": "str"},
}

NOTIFICATION_FIELD_MAP: dict[str, dict[str, Any]] = {
    "HITOKOTO": {"label": "一言文案", "type": "bool"},
    "TG_BOT_TOKEN": {"label": "Telegram Bot Token", "type": "str"},
    "TG_USER_ID": {"label": "Telegram 用户 ID", "type": "str"},
    "TG_API_HOST": {"label": "Telegram API 地址", "type": "str"},
    "TG_PROXY_AUTH": {"label": "Telegram 代理认证", "type": "str"},
    "TG_PROXY_HOST": {"label": "Telegram 代理地址", "type": "str"},
    "TG_PROXY_PORT": {"label": "Telegram 代理端口", "type": "str"},
    "SMTP_SERVER": {"label": "SMTP 服务器", "type": "str"},
    "SMTP_SSL": {"label": "SMTP SSL", "type": "bool"},
    "SMTP_EMAIL": {"label": "SMTP 发件邮箱", "type": "str"},
    "SMTP_PASSWORD": {"label": "SMTP 密码", "type": "str"},
    "SMTP_NAME": {"label": "SMTP 发件名称", "type": "str"},
    "SMTP_EMAIL_TO": {"label": "SMTP 收件邮箱", "type": "str"},
    "SMTP_NAME_TO": {"label": "SMTP 收件名称", "type": "str"},
    "WEBHOOK_URL": {"label": "Webhook 地址", "type": "str"},
    "WEBHOOK_METHOD": {"label": "Webhook 方法", "type": "str"},
    "WEBHOOK_HEADERS": {"label": "Webhook 请求头", "type": "str"},
    "WEBHOOK_BODY": {"label": "Webhook 请求体", "type": "str"},
    "WEBHOOK_CONTENT_TYPE": {"label": "Webhook Content-Type", "type": "str"},
}


def _pretty_setting_key(key: str) -> str:
    parts = [part for part in str(key).replace(".", " ").split() if part]
    tokens: list[str] = []
    preserve = {"tg", "tmdb", "smtp", "url", "api", "id", "qq"}
    for part in parts:
        for token in str(part).split("_"):
            raw = token.strip()
            if not raw:
                continue
            if raw.lower() in preserve:
                tokens.append(raw.upper())
            elif raw.isupper():
                tokens.append(raw)
            else:
                tokens.append(raw.replace("-", " ").title())
    return " ".join(tokens) or key


def _infer_setting_type(current: Any, field: str) -> str:
    if isinstance(current, bool):
        return "bool"
    if isinstance(current, int) and not isinstance(current, bool):
        return "int"
    if isinstance(current, float):
        return "float"
    lowered = str(field or "").lower()
    if lowered.startswith("has_") or lowered.endswith("_enabled") or lowered == "enabled":
        return "bool"
    return "str"


def _setting_field_meta(domain: str, field: str, current: Any) -> dict[str, Any]:
    if domain == "notifications":
        meta = dict(NOTIFICATION_FIELD_MAP.get(field, {}))
    else:
        meta = dict(SETTING_FIELD_MAP.get(domain, {}).get(field, {}))
    meta.setdefault("key", field)
    meta.setdefault("label", _pretty_setting_key(field))
    meta.setdefault("type", _infer_setting_type(current, field))
    return meta


def _resource_source_fields(values: dict[str, Any]) -> list[dict[str, Any]]:
    fields: list[dict[str, Any]] = []
    for item in values.get("sources") or []:
        source_key = str(item.get("key") or "").strip()
        if not source_key:
            continue
        source_name = source_key.upper() if source_key.islower() else source_key
        for inner_key, meta in RESOURCE_SOURCE_FIELD_MAP.items():
            if inner_key not in item:
                continue
            fields.append(
                {
                    "key": f"{source_key}.{inner_key}",
                    "label": f"{source_name} · {meta.get('label')}",
                    "type": meta.get("type") or _infer_setting_type(item.get(inner_key), inner_key),
                }
            )
    return fields


def _setting_fields(actions: SettingsActions, domain: str, values: dict[str, Any], *, page: int = 1) -> tuple[list[dict[str, Any]], int | None, int | None]:
    if domain == "resource_sources":
        return _resource_source_fields(values), None, None
    if domain == "notifications":
        keys = actions.raw_notification_keys()
        page_size = 12
        start = max(0, (page - 1) * page_size)
        fields = [_setting_field_meta(domain, key, values.get(key)) for key in keys[start : start + page_size]]
        return editor.editor_fields(fields), len(keys), page_size
    fields: list[dict[str, Any]] = []
    for key, value in values.items():
        fields.append(_setting_field_meta(domain, str(key), value))
    return editor.editor_fields(fields), None, None


def _setting_display_values(domain: str, values: dict[str, Any]) -> dict[str, Any]:
    if domain != "resource_sources":
        return dict(values or {})
    display: dict[str, Any] = {}
    for item in values.get("sources") or []:
        source_key = str(item.get("key") or "").strip()
        if not source_key:
            continue
        display[source_key] = {}
        for inner_key, inner_value in item.items():
            if inner_key == "key":
                continue
            display[source_key][str(inner_key)] = inner_value
    return display


def _current_value(domain: str, field: str, values: dict[str, Any]) -> Any:
    if domain != "resource_sources":
        return values.get(field)
    source_key, _, source_field = field.partition(".")
    for item in values.get("sources") or []:
        if str(item.get("key") or "") == source_key:
            return item.get(source_field)
    return None


def show_settings_menu(bot: TelegramBotHandler, db: Session, chat_id: int, *, message_id: int | None = None) -> None:
    domains = bot._actions(db).list_setting_domains()
    mid = bot._edit_or_send(chat_id, settings_domains_message(domains), message_id=message_id, reply_markup=settings_domains_keyboard(domains))
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, scene="settings", step="idle", context={}, last_message_id=mid)
    db.commit()


def show_setting_domain(bot: TelegramBotHandler, db: Session, chat_id: int, domain_key: str, *, page: int = 1, message_id: int | None = None) -> None:
    domain = bot._actions(db).get_setting_domain(domain_key)
    values = domain.get("values") or {}
    display_values = _setting_display_values(domain_key, values)
    fields, total, page_size = _setting_fields(bot._actions(db), domain_key, values, page=page)
    mid = bot._edit_or_send(
        chat_id,
        setting_domain_message(domain, fields, values=display_values),
        message_id=message_id,
        reply_markup=setting_domain_keyboard(
            domain_key,
            fields,
            display_values,
            page=page,
            total=total,
            page_size=page_size,
            test_notify=(domain_key == "notifications"),
        ),
    )
    save_session_data(db, chat_id=chat_id, user_id=bot.config.user_id, scene="settings_domain", step="idle", context={"domain": domain_key, "page": page}, last_message_id=mid)
    db.commit()


def dispatch_settings(bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
    action = parts[0] if parts else "menu"
    if action == "domain":
        domain = parts[1]
        page = int(parts[2]) if len(parts) > 2 and str(parts[2]).isdigit() else 1
        show_setting_domain(bot, db, chat_id, domain, page=page, message_id=message_id)
    elif action == "field":
        domain = parts[1]
        field = parts[2]
        handle_settings_field_click(bot, db, chat_id, message_id, domain, field)
    elif action == "testnotify":
        current = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
        current_page = int((current.context or {}).get("page") or 1)
        results = bot._actions(db).send_notification_test("TG 测试通知", "这是一条来自 TG 控制台的测试消息。")
        lines = ["通知测试结果"] + [f"{x.get('channel')}: {'ok' if x.get('ok') else x.get('error') or 'failed'}" for x in results]
        bot._edit_or_send(
            chat_id,
            "\n".join(lines),
            message_id=message_id,
            reply_markup=keyboard([[button("⚙️ 返回通知配置", "cfg", "domain", "notifications", current_page)], [button("🏠 首页", "home")]]),
        )
    else:
        show_settings_menu(bot, db, chat_id, message_id=message_id)


def handle_settings_field_click(bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, domain: str, field: str) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    page = int((session.context or {}).get("page") or 1)
    domain_data = bot._actions(db).get_setting_domain(domain)
    values = domain_data.get("values") or {}
    current = _current_value(domain, field, values)
    meta = _setting_field_meta(domain, field, current)
    if str(meta.get("type") or "") == "bool":
        bot._actions(db).update_setting_value(domain, field, not current)
        show_setting_domain(bot, db, chat_id, domain, page=page, message_id=message_id)
        return
    save_session_data(
        db,
        chat_id=chat_id,
        user_id=bot.config.user_id,
        scene="settings_input",
        step="await_field_input",
        context={"domain": domain, "field": field, "kind": "settings", "page": page},
        last_message_id=message_id,
    )
    db.commit()
    bot._show_back_cancel_home(chat_id, editor.field_prompt(meta), message_id=message_id)


def handle_settings_input(
    bot: TelegramBotHandler, db: Session, chat_id: int, text: str, session: TelegramSessionData
) -> None:
    ctx = dict(session.context or {})
    field = str(ctx.get("field") or "")
    domain = str(ctx.get("domain") or "")
    values = bot._actions(db).get_setting_domain(domain).get("values") or {}
    current = _current_value(domain, field, values)
    meta = _setting_field_meta(domain, field, current)
    value = editor.parse_scalar(text, str(meta.get("type") or "str"))
    bot._actions(db).update_setting_value(domain, field, value)
    show_setting_domain(bot, db, chat_id, domain, page=int(ctx.get("page") or 1), message_id=session.last_message_id)
