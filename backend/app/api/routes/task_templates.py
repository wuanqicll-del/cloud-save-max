from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.deps import require_permissions
from app.core.permissions import TASK_WRITE
from app.db.session import get_db
from app.models.system_setting import SystemSetting
from app.models.task_template import TaskTemplate
from app.services.drama_sizes import size_steps

router = APIRouter()
DEFAULT_KEYS = {"电视剧": "default_drama_template_id", "综艺": "default_variety_template_id"}


class TemplateDefaultIn(BaseModel):
    category: Literal["电视剧", "综艺"]
    template_id: int | None = Field(gt=0)


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    config: dict[str, Any] = Field(default_factory=dict)


class TemplateUpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=128)
    config: dict[str, Any] | None = None


class TemplateOut(BaseModel):
    id: int
    name: str
    config: dict[str, Any]
    created_at: str | None = None
    updated_at: str | None = None


def _to_out(row: TaskTemplate) -> TemplateOut:
    config = {}
    try:
        config = json.loads(row.config_json) if row.config_json else {}
    except Exception:
        pass
    return TemplateOut(
        id=row.id,
        name=row.name,
        config=config,
        created_at=str(row.created_at) if row.created_at else None,
        updated_at=str(row.updated_at) if row.updated_at else None,
    )


@router.get("", response_model=list[TemplateOut])
def list_templates(db: Session = Depends(get_db)):
    rows = db.execute(select(TaskTemplate).order_by(TaskTemplate.id.desc())).scalars().all()
    return [_to_out(r) for r in rows]


@router.get("/options")
def template_options(db: Session = Depends(get_db)):
    templates = list_templates(db)
    ids = {str(t.id): t.id for t in templates}
    settings = db.scalars(select(SystemSetting).where(SystemSetting.key.in_(DEFAULT_KEYS.values())))
    values = {s.key: s.value for s in settings}
    defaults = {category: ids.get(values.get(key, "")) for category, key in DEFAULT_KEYS.items()}
    return {"templates": templates, "defaults": defaults}


@router.patch("/defaults", dependencies=[Depends(require_permissions(TASK_WRITE))])
def set_template_default(payload: TemplateDefaultIn, db: Session = Depends(get_db)):
    key = DEFAULT_KEYS[payload.category]
    if payload.template_id is not None and db.get(TaskTemplate, payload.template_id) is None:
        raise HTTPException(status_code=404, detail="模板不存在")
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    if payload.template_id is None:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(SystemSetting(key=key, value=str(payload.template_id)))
    else:
        row.value = str(payload.template_id)
    db.commit()
    return payload


@router.post("", response_model=TemplateOut)
def create_template(payload: TemplateIn, db: Session = Depends(get_db)):
    size_steps(payload.config.get('min_size'))
    row = TaskTemplate(
        name=payload.name,
        config_json=json.dumps(payload.config, ensure_ascii=False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _to_out(row)


@router.patch("/{template_id:int}", response_model=TemplateOut)
def update_template(template_id: int, payload: TemplateUpdateIn, db: Session = Depends(get_db)):
    row = db.execute(select(TaskTemplate).where(TaskTemplate.id == template_id)).scalars().first()
    if row is None:
        raise HTTPException(status_code=404, detail="模板不存在")
    if payload.name is not None:
        row.name = payload.name
    if payload.config is not None:
        size_steps(payload.config.get('min_size'))
        row.config_json = json.dumps(payload.config, ensure_ascii=False)
    db.commit()
    db.refresh(row)
    return _to_out(row)


@router.delete("/{template_id:int}")
def delete_template(template_id: int, db: Session = Depends(get_db)):
    row = db.execute(select(TaskTemplate).where(TaskTemplate.id == template_id)).scalars().first()
    if row is None:
        raise HTTPException(status_code=404, detail="模板不存在")
    db.execute(delete(SystemSetting).where(
        SystemSetting.key.in_(DEFAULT_KEYS.values()), SystemSetting.value == str(template_id)
    ))
    db.delete(row)
    db.commit()
    return {"success": True}
