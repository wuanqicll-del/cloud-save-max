from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import require_permissions
from app.core.permissions import TASK_WRITE
from app.db.session import get_db
from app.models.task_template import TaskTemplate
from app.schemas.task_template import TemplateDefaultIn, TemplateIn, TemplateOut, TemplateUpdateIn
from app.services.drama import templates

router = APIRouter()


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
    return [_to_out(row) for row in templates.list_templates(db)]


@router.get("/options")
def template_options(db: Session = Depends(get_db)):
    rows, defaults = templates.template_options(db)
    return {"templates": [_to_out(row) for row in rows], "defaults": defaults}


@router.patch("/defaults", dependencies=[Depends(require_permissions(TASK_WRITE))])
def set_template_default(payload: TemplateDefaultIn, db: Session = Depends(get_db)):
    if not templates.set_default(db, payload.category, payload.template_id):
        raise HTTPException(status_code=404, detail="模板不存在")
    db.commit()
    return payload


@router.post("", response_model=TemplateOut)
def create_template(payload: TemplateIn, db: Session = Depends(get_db)):
    row = templates.create_template(db, name=payload.name, config=payload.config)
    db.commit()
    db.refresh(row)
    return _to_out(row)


@router.patch("/{template_id:int}", response_model=TemplateOut)
def update_template(template_id: int, payload: TemplateUpdateIn, db: Session = Depends(get_db)):
    row = templates.update_template(db, template_id, name=payload.name, config=payload.config)
    if row is None:
        raise HTTPException(status_code=404, detail="模板不存在")
    db.commit()
    db.refresh(row)
    return _to_out(row)


@router.delete("/{template_id:int}")
def delete_template(template_id: int, db: Session = Depends(get_db)):
    if not templates.delete_template(db, template_id):
        raise HTTPException(status_code=404, detail="模板不存在")
    db.commit()
    return {"success": True}
