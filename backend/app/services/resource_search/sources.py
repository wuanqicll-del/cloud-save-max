from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.errors import bad_request
from app.db.session import engine
from app.models.resource_search_source import ResourceSearchSource


SOURCE_KEYS = ("cloudsaver", "pansou")
PANSOU_RECHECK_DEFAULT = 8


def load_config(value: str) -> dict[str, Any]:
    try:
        obj = json.loads(value or "")
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def dump_config(value: dict[str, Any]) -> str:
    return json.dumps(value or {}, ensure_ascii=False)


def ensure_default_sources(db: Session) -> dict[str, ResourceSearchSource]:
    query = select(ResourceSearchSource).execution_options(populate_existing=True)
    try:
        existing = {r.key: r for r in db.scalars(query)}
    except OperationalError as e:
        if "no such table: resource_search_sources" not in str(e):
            raise
        ResourceSearchSource.__table__.create(bind=engine, checkfirst=True)
        existing = {r.key: r for r in db.scalars(query)}
    for key in SOURCE_KEYS:
        if key in existing:
            continue
        row = ResourceSearchSource(key=key, enabled=False, config_json=dump_config({}))
        db.add(row)
        db.flush()
        existing[key] = row
    return existing


def store_refreshed_token(db: Session, original: str, token: str) -> bool:
    # A slow login must not undo an edit made while the search was running.
    replacement = dump_config({**load_config(original), "token": token})
    saved = db.execute(update(ResourceSearchSource).where(
        ResourceSearchSource.key == "cloudsaver",
        ResourceSearchSource.enabled.is_(True),
        ResourceSearchSource.config_json == original,
    ).values(config_json=replacement))
    return saved.rowcount == 1


def pansou_recheck_delay(cfg: dict[str, Any]) -> int:
    seconds = cfg.get("recheck_delay_seconds")
    return seconds if type(seconds) is int and 0 <= seconds <= 30 else PANSOU_RECHECK_DEFAULT


def list_sources(db: Session) -> list[dict[str, Any]]:
    rows = ensure_default_sources(db)
    out: list[dict[str, Any]] = []
    for key in SOURCE_KEYS:
        row = rows[key]
        cfg = load_config(row.config_json or "")
        item: dict[str, Any] = {"key": row.key, "enabled": bool(row.enabled), "server": None, "username": None, "password": None, "token": None}
        if key == "cloudsaver":
            item["server"] = cfg.get("server") or None
            item["username"] = cfg.get("username") or None
            item["token"] = cfg.get("token") or None
            item["password"] = None
        elif key == "pansou":
            item["server"] = cfg.get("server") or None
            item["recheck_delay_seconds"] = pansou_recheck_delay(cfg)
        out.append(item)
    return out


def update_source(db: Session, key: str, payload: dict[str, Any]) -> ResourceSearchSource:
    key = str(key or "").strip()
    if key not in SOURCE_KEYS:
        raise bad_request("RESOURCE_SEARCH_SOURCE_INVALID", "不支持的搜索源")

    rows = ensure_default_sources(db)
    row = rows[key]
    cfg = load_config(row.config_json or "")

    if "enabled" in payload and payload["enabled"] is not None:
        row.enabled = bool(payload["enabled"])

    if "server" in payload and payload["server"] is not None:
        cfg["server"] = str(payload["server"] or "").strip()

    if key == "pansou":
        if payload.get("recheck_delay_seconds") is not None:
            cfg["recheck_delay_seconds"] = payload["recheck_delay_seconds"]
        row.config_json = dump_config(cfg)
        db.flush()
        return row

    if "username" in payload and payload["username"] is not None:
        cfg["username"] = str(payload["username"] or "").strip()
    if "token" in payload and payload["token"] is not None:
        cfg["token"] = str(payload["token"] or "").strip()

    if "password" in payload and payload["password"] is not None:
        pw = str(payload["password"] or "")
        if pw.strip():
            cfg["password"] = pw

    row.config_json = dump_config(cfg)
    db.flush()
    return row
