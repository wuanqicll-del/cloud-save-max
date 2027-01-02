from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.deps import require_permissions
from app.core.permissions import TASK_READ, TASK_WRITE
from app.db.session import get_db
from app.schemas.system_settings import FilterWordRule, FilterWordRuleListOut, SystemSettingOut, SystemSettingUpdateIn
from app.services.shares.settings import load_filter_rules, load_sharer_settings, save_filter_rules, update_sharer_settings


router = APIRouter()


@router.get("/sharer-filter", response_model=SystemSettingOut, dependencies=[Depends(require_permissions(TASK_READ))])
def get_sharer_filter_settings(db: Session = Depends(get_db)) -> SystemSettingOut:
    return SystemSettingOut(**load_sharer_settings(db))


@router.patch("/sharer-filter", response_model=SystemSettingOut, dependencies=[Depends(require_permissions(TASK_WRITE))])
def update_sharer_filter_settings(
    payload: SystemSettingUpdateIn,
    db: Session = Depends(get_db),
) -> SystemSettingOut:
    update_sharer_settings(db, **payload.model_dump(exclude_none=True))
    db.commit()
    return SystemSettingOut(**load_sharer_settings(db))


@router.get("/filter-rules", response_model=FilterWordRuleListOut, dependencies=[Depends(require_permissions(TASK_READ))])
def get_filter_rules(db: Session = Depends(get_db)) -> FilterWordRuleListOut:
    rules = [FilterWordRule(name=r["name"], keywords=r.get("keywords", "")) for r in load_filter_rules(db)]
    return FilterWordRuleListOut(rules=rules)


@router.put("/filter-rules", response_model=FilterWordRuleListOut, dependencies=[Depends(require_permissions(TASK_WRITE))])
def replace_filter_rules(payload: FilterWordRuleListOut, db: Session = Depends(get_db)) -> FilterWordRuleListOut:
    rules = [{"name": r.name, "keywords": r.keywords} for r in payload.rules]
    save_filter_rules(db, rules)
    db.commit()
    return payload
