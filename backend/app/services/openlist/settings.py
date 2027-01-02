from __future__ import annotations

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import bad_request
from app.models.openlist_setting import OpenListSetting
from app.schemas.openlist_settings import AggregateDefaults
from app.thirdparty.openlist_client import OpenListClient


def _first_setting(db: Session) -> OpenListSetting | None:
    return db.scalar(select(OpenListSetting).order_by(OpenListSetting.id.asc()).limit(1))


def get_openlist_client(db: Session) -> OpenListClient:
    setting = _first_setting(db)
    if setting is not None:
        url = str(setting.url or "").strip()
        token = str(setting.token or "").strip()
        if url and token:
            return OpenListClient(url, token=token)
    raise bad_request("OPENLIST_NOT_CONFIGURED", '请到"系统设置"中配置 OpenList')


def get_or_create_openlist_setting(db: Session) -> OpenListSetting:
    item = _first_setting(db)
    if item is None:
        item = OpenListSetting(url=None, token=None)
        db.add(item)
        db.flush()
    return item


def load_aggregate_defaults(item: OpenListSetting) -> AggregateDefaults:
    raw = item.aggregate_defaults_json
    if raw:
        try:
            return AggregateDefaults.model_validate_json(raw)
        except ValidationError:
            pass
    return AggregateDefaults()


def load_openlist_config(item: OpenListSetting) -> dict[str, object]:
    url = str(getattr(item, "url", "") or "").strip() or None
    token = str(getattr(item, "token", "") or "").strip()
    return {"url": url, "has_token": bool(token), "aggregate_defaults": load_aggregate_defaults(item).model_dump()}


def update_openlist_setting(db: Session, *, payload: dict[str, object]) -> OpenListSetting:
    item = get_or_create_openlist_setting(db)
    if "url" in payload:
        url = payload.get("url")
        if url is None:
            item.url = None
        else:
            item.url = str(url).strip() or None
    if "token" in payload:
        token = payload.get("token")
        if token is not None:
            t = str(token).strip()
            if t:
                item.token = t
    if "aggregate_defaults" in payload:
        defaults = payload["aggregate_defaults"]
        if defaults is None:
            item.aggregate_defaults_json = None
        else:
            changes = AggregateDefaults.model_validate(defaults).model_dump(exclude_unset=True)
            merged = {**load_aggregate_defaults(item).model_dump(), **changes}
            item.aggregate_defaults_json = AggregateDefaults.model_validate(merged).model_dump_json()
    db.flush()
    return item
