from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.extensions.runtime.plugin_loader import sync_plugin_definitions
from app.models.plugin_definition import PluginDefinition
from app.services.plugins.catalog import find_definition, write_config


def list_plugins(db: Session) -> list[PluginDefinition]:
    return sync_plugin_definitions(db)


def get_plugin(db: Session, plugin_key: str) -> PluginDefinition:
    sync_plugin_definitions(db)
    plugin = find_definition(db, PluginDefinition, plugin_key)
    if plugin is None:
        raise not_found('PLUGIN_NOT_FOUND', '插件不存在')
    return plugin


def update_plugin(
    db: Session,
    plugin_key: str,
    *,
    enabled: bool | None = None,
    priority: int | None = None,
    config: dict[str, Any] | None = None,
) -> PluginDefinition:
    plugin = get_plugin(db, plugin_key)
    if plugin.config is None:
        raise not_found('PLUGIN_CONFIG_NOT_FOUND', '插件配置不存在')
    write_config(db, plugin.config, enabled=enabled, priority=priority, config=config)
    return plugin
