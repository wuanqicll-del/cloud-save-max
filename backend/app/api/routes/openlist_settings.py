from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, get_current_user, require_permissions
from app.core.permissions import SYNC_READ, TASK_READ, TASK_WRITE
from app.db.session import get_db
from app.schemas.path_browse import PathBrowseIn, PathBrowseOut
from app.schemas.openlist_settings import OpenListConfigOut, OpenListConfigUpdateIn
from app.services import audit
from app.services.openlist.browse import browse_openlist
from app.services.openlist.settings import (
    get_openlist_client,
    get_or_create_openlist_setting,
    load_openlist_config,
    update_openlist_setting,
)


router = APIRouter()


@router.get("/config", response_model=OpenListConfigOut, dependencies=[Depends(require_permissions(TASK_READ))])
def get_openlist_config(db: Session = Depends(get_db)) -> OpenListConfigOut:
    item = get_or_create_openlist_setting(db)
    data = load_openlist_config(item)
    return OpenListConfigOut(**data)


@router.patch("/config", response_model=OpenListConfigOut, dependencies=[Depends(require_permissions(TASK_WRITE))])
def patch_openlist_config(
    request: Request,
    payload: OpenListConfigUpdateIn,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OpenListConfigOut:
    item = update_openlist_setting(db, payload=payload.model_dump(exclude_unset=True))
    audit.write_audit_log(
        db,
        actor_user_id=current.user.id,
        action="openlist.config.update",
        target_type="openlist_setting",
        target_id="config",
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        success=True,
    )
    db.commit()
    db.refresh(item)
    data = load_openlist_config(item)
    return OpenListConfigOut(**data)


@router.post("/browse", response_model=PathBrowseOut, dependencies=[Depends(require_permissions(SYNC_READ))])
def post_openlist_browse(payload: PathBrowseIn, db: Session = Depends(get_db)) -> PathBrowseOut:
    result = browse_openlist(
        get_openlist_client(db), payload.path, max_items=payload.max_items, refresh=bool(payload.refresh), profile="web"
    )
    return PathBrowseOut(**result)
