from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, get_current_user, require_permissions
from app.core.permissions import PLUGIN_READ, PLUGIN_WRITE
from app.db.session import get_db
from app.extensions.runtime.sync_plugin_loader import SyncPluginLoader
from app.schemas.plugin import PluginOut, PluginUpdateIn
from app.services import audit
from app.services.plugins.catalog import descriptor_map, plugin_out, reload_definition
from app.services.plugins.sync import list_sync_plugins, update_sync_plugin


router = APIRouter()


@router.get("", response_model=list[PluginOut], dependencies=[Depends(require_permissions(PLUGIN_READ))])
def get_sync_plugins(db: Session = Depends(get_db)):
    descriptors = descriptor_map(SyncPluginLoader())
    return [plugin_out(item, descriptors) for item in list_sync_plugins(db)]


@router.post("/refresh", response_model=list[PluginOut], dependencies=[Depends(require_permissions(PLUGIN_WRITE))])
def post_refresh_sync_plugins(request: Request, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    items = list_sync_plugins(db)
    audit.write_audit_log(
        db,
        actor_user_id=current.user.id,
        action="sync_plugin.refresh",
        target_type="sync_plugin",
        target_id="*",
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        success=True,
    )
    db.commit()
    descriptors = descriptor_map(SyncPluginLoader())
    return [plugin_out(item, descriptors) for item in items]


@router.patch("/{plugin_key}", response_model=PluginOut, dependencies=[Depends(require_permissions(PLUGIN_WRITE))])
def patch_sync_plugin(request: Request, plugin_key: str, payload: PluginUpdateIn, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    item = update_sync_plugin(db, plugin_key, **payload.model_dump(exclude_unset=True))
    audit.write_audit_log(
        db,
        actor_user_id=current.user.id,
        action="sync_plugin.update",
        target_type="sync_plugin",
        target_id=plugin_key,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        success=True,
    )
    db.commit()
    reload_definition(db, item)
    return plugin_out(item, descriptor_map(SyncPluginLoader()))
