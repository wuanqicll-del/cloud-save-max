from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.extensions.runtime.sync_plugin_loader import sync_sync_plugin_definitions
from app.models.sync_plugin_definition import SyncPluginDefinition
from app.services.plugins.catalog import find_definition, write_config


def list_sync_plugins(db: Session) -> list[SyncPluginDefinition]:
    return sync_sync_plugin_definitions(db)


def get_sync_plugin(db: Session, plugin_key: str) -> SyncPluginDefinition:
    sync_sync_plugin_definitions(db)
    plugin = find_definition(db, SyncPluginDefinition, plugin_key)
    if plugin is None:
        raise not_found("SYNC_PLUGIN_NOT_FOUND", "同步插件不存在")
    return plugin


def update_sync_plugin(
    db: Session,
    plugin_key: str,
    *,
    enabled: bool | None = None,
    priority: int | None = None,
    config: dict[str, Any] | None = None,
) -> SyncPluginDefinition:
    plugin = get_sync_plugin(db, plugin_key)
    if plugin.config is None:
        raise not_found("SYNC_PLUGIN_CONFIG_NOT_FOUND", "同步插件配置不存在")
    write_config(db, plugin.config, enabled=enabled, priority=priority, config=config)
    return plugin
