from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.services.notifications import legacy_notify
from app.services.notifications.settings import get_or_create_notification_setting, load_notification_config


def send_test(
    title: str,
    content: str,
    *,
    config: dict[str, Any],
    channels: list[str] | None = None,
) -> list[dict[str, Any]]:
    merged = dict(legacy_notify.DEFAULT_PUSH_CONFIG)
    merged.update(config or {})
    return legacy_notify.send(title, content, ignore_default_config=True, channels=channels, **merged)


def _should_send(config: dict[str, Any], title: str, content: str) -> bool:
    """检查通知是否应该发送（基于关键词过滤/排除）"""
    text = f"{title} {content}".lower()

    # 排除关键词
    exclude_keywords = [word.lower() for k in (config.get("__exclude_keywords") or []) if (word := str(k).strip())]
    if exclude_keywords:
        exclude_mode = str(config.get("__exclude_mode") or "any").strip()
        exclude = all if exclude_mode == "all" else any
        if exclude(k in text for k in exclude_keywords):
            return False

    # 包含关键词（只有包含才发送）
    filter_keywords = [word.lower() for k in (config.get("__filter_keywords") or []) if (word := str(k).strip())]
    if filter_keywords:
        filter_mode = str(config.get("__filter_mode") or "all").strip()
        include = any if filter_mode == "any" else all
        return include(k in text for k in filter_keywords)

    return True


def send_runtime(
    db: Session,
    title: str,
    content: str,
    *,
    channels: list[str] | None = None,
) -> list[dict[str, Any]]:
    if not content:
        return []
    item = get_or_create_notification_setting(db)
    config = load_notification_config(item)
    merged = dict(legacy_notify.DEFAULT_PUSH_CONFIG)
    merged.update(config or {})
    if not _should_send(merged, title, content):
        return []
    try:
        return legacy_notify.send(title, content, ignore_default_config=True, channels=channels, **merged)
    except Exception:
        return []
