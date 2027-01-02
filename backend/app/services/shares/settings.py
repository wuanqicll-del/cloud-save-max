from __future__ import annotations

import json

from sqlalchemy.orm import Session

from app.models.system_setting import SystemSetting
from app.db.session import SessionLocal


DEFAULTS = {
    "preferred_sharers": "",
    "blocked_sharers": "",
    "validate_batch_size": "5",
    "preview_cache_ttl_seconds": "300",
    "transfer_preview_cache_minutes": "10",
}


def get_setting(db: Session, key: str) -> str:
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    return row.value if row else DEFAULTS.get(key, "")


def set_setting(db: Session, key: str, value: str, description: str = "") -> None:
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    if row:
        row.value = value
    else:
        db.add(SystemSetting(key=key, value=value, description=description))


def sharer_names(db: Session, key: str) -> set[str]:
    return {name.strip() for name in (get_setting(db, key) or "").split("|") if name.strip()}


def load_sharer_settings(db: Session) -> dict:
    values = DEFAULTS.copy()
    rows = db.query(SystemSetting).filter(SystemSetting.key.in_(tuple(values)))
    values.update((row.key, row.value) for row in rows)
    return {
        **values,
        "validate_batch_size": int(values["validate_batch_size"] or DEFAULTS["validate_batch_size"]),
        "preview_cache_ttl_seconds": int(values["preview_cache_ttl_seconds"] or DEFAULTS["preview_cache_ttl_seconds"]),
        "transfer_preview_cache_minutes": int(values["transfer_preview_cache_minutes"] or DEFAULTS["transfer_preview_cache_minutes"]),
    }


def _limit_batch_size(value: int) -> int:
    return max(1, min(20, value))


def _limit_cache_ttl(value: int) -> int:
    return max(30, min(3600, value))


def update_sharer_settings(db: Session, *, preferred_sharers: str | None = None, blocked_sharers: str | None = None,
                           validate_batch_size: int | None = None, preview_cache_ttl_seconds: int | None = None,
                           transfer_preview_cache_minutes: int | None = None) -> None:
    if preferred_sharers is not None:
        set_setting(db, "preferred_sharers", preferred_sharers, "优选分享者列表，多个昵称用竖线分隔")
    if blocked_sharers is not None:
        set_setting(db, "blocked_sharers", blocked_sharers, "屏蔽分享者列表，多个昵称用竖线分隔")
    if validate_batch_size is not None:
        v = _limit_batch_size(validate_batch_size)
        set_setting(db, "validate_batch_size", str(v), "搜索验证并行数")
    if preview_cache_ttl_seconds is not None:
        v = _limit_cache_ttl(preview_cache_ttl_seconds)
        set_setting(db, "preview_cache_ttl_seconds", str(v), "文件列表缓存时长（秒）")
    if transfer_preview_cache_minutes is not None:
        set_setting(db, "transfer_preview_cache_minutes", str(transfer_preview_cache_minutes), "转存预览缓存时长（分钟）")


def validation_batch_size(db: Session) -> int:
    try:
        return _limit_batch_size(int(get_setting(db, "validate_batch_size")))
    except Exception:
        return int(DEFAULTS["validate_batch_size"])


def preview_cache_ttl() -> int:
    try:
        with SessionLocal() as db:
            value = get_setting(db, "preview_cache_ttl_seconds")
            if value:
                return _limit_cache_ttl(int(value))
    except Exception:
        pass
    return int(DEFAULTS["preview_cache_ttl_seconds"])


def load_filter_rules(db: Session) -> list[dict]:
    raw = get_setting(db, "filter_word_rules")
    if not raw:
        return []
    try:
        return json.loads(raw)
    except Exception:
        return []


def save_filter_rules(db: Session, rules: list[dict]) -> None:
    set_setting(db, "filter_word_rules", json.dumps(rules, ensure_ascii=False), "关键词过滤规则列表")
