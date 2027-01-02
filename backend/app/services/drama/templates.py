"""Task templates and category defaults in the caller's transaction."""
import json
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.system_setting import SystemSetting
from app.models.task_template import TaskTemplate
from app.services.drama.sizes import size_steps


DEFAULT_KEYS = {"电视剧": "default_drama_template_id", "综艺": "default_variety_template_id"}


def list_templates(db: Session):
    return db.scalars(select(TaskTemplate).order_by(TaskTemplate.id.desc())).all()


def template_options(db: Session):
    rows = list_templates(db)
    ids = {str(t.id): t.id for t in rows}
    settings = db.scalars(select(SystemSetting).where(SystemSetting.key.in_(DEFAULT_KEYS.values())))
    values = {s.key: s.value for s in settings}
    defaults = {category: ids.get(values.get(key, "")) for category, key in DEFAULT_KEYS.items()}
    return rows, defaults


def set_default(db: Session, category: str, template_id: int | None) -> bool:
    key = DEFAULT_KEYS[category]
    if template_id is not None and db.get(TaskTemplate, template_id) is None:
        return False
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    if template_id is None:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(SystemSetting(key=key, value=str(template_id)))
    else:
        row.value = str(template_id)
    return True


def _encode_config(config: dict[str, Any]) -> str:
    size_steps(config.get('min_size'))
    return json.dumps(config, ensure_ascii=False)


def create_template(db: Session, *, name: str, config: dict[str, Any]) -> TaskTemplate:
    row = TaskTemplate(name=name, config_json=_encode_config(config))
    db.add(row)
    return row


def update_template(db: Session, template_id: int, *, name: str | None, config: dict[str, Any] | None) -> TaskTemplate | None:
    row = db.get(TaskTemplate, template_id)
    if row is None:
        return None
    if name is not None:
        row.name = name
    if config is not None:
        row.config_json = _encode_config(config)
    return row


def delete_template(db: Session, template_id: int) -> bool:
    row = db.get(TaskTemplate, template_id)
    if row is None:
        return False
    db.execute(delete(SystemSetting).where(
        SystemSetting.key.in_(DEFAULT_KEYS.values()), SystemSetting.value == str(template_id)
    ))
    db.delete(row)
    return True
