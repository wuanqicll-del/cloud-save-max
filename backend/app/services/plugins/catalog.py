"""Shared configuration and presentation for the two plugin catalogs."""
from __future__ import annotations

import json
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.plugin_config import PluginConfig
from app.models.plugin_definition import PluginDefinition
from app.models.sync_plugin_config import SyncPluginConfig
from app.models.sync_plugin_definition import SyncPluginDefinition
from app.schemas.plugin import PluginOut

if TYPE_CHECKING:
    from app.extensions.runtime.plugin_loader import PluginDescriptor, PluginLoader
    from app.extensions.runtime.sync_plugin_loader import SyncPluginDescriptor, SyncPluginLoader


Definition = TypeVar('Definition', PluginDefinition, SyncPluginDefinition)


def sync_definitions(
    db: Session,
    descriptors: Iterable[PluginDescriptor | SyncPluginDescriptor],
    model: type[Definition],
    config_model: type[PluginConfig] | type[SyncPluginConfig],
) -> list[Definition]:
    existing = {item.plugin_key: item for item in db.scalars(select(model))}
    seen = set()
    for order, descriptor in enumerate(descriptors, start=1):
        seen.add(descriptor.plugin_key)
        definition = existing.get(descriptor.plugin_key)
        if definition is None:
            definition = model(plugin_key=descriptor.plugin_key)
            db.add(definition)
        definition.module_name = descriptor.module_name
        definition.source_type = descriptor.source_type
        definition.version = descriptor.version
        definition.installed = True

        # User settings survive discovery; task defaults follow the plugin's current schema.
        if definition.config is None:
            definition.config = config_model(enabled=True, priority=order, runtime_status='discovered')
        config = definition.config
        if not config.config_json:
            config.config_json = json.dumps(descriptor.default_config, ensure_ascii=False)
        config.default_task_config_json = json.dumps(descriptor.default_task_config, ensure_ascii=False)
        if config.priority is None:
            config.priority = order

    for key, definition in existing.items():
        if key not in seen:
            definition.installed = False
            if definition.config is not None and definition.config.runtime_status != 'error':
                definition.config.runtime_status = 'missing'

    db.flush()
    query = select(model).options(selectinload(model.config)).order_by(model.plugin_key.asc())
    return db.execute(query).scalars().all()


def find_definition(db: Session, model: type[Definition], plugin_key: str) -> Definition | None:
    query = select(model).options(selectinload(model.config)).where(model.plugin_key == plugin_key)
    return db.execute(query).scalars().first()


def write_config(
    db: Session,
    row: PluginConfig | SyncPluginConfig,
    *,
    enabled: bool | None,
    priority: int | None,
    config: dict[str, Any] | None,
) -> None:
    if enabled is not None:
        row.enabled = enabled
    if priority is not None:
        row.priority = priority
    if config is not None:
        row.config_json = json.dumps(config, ensure_ascii=False)
    db.flush()


def reload_definition(db: Session, item: PluginDefinition | SyncPluginDefinition) -> None:
    db.refresh(item)
    if item.config is not None:
        db.refresh(item.config)


def descriptor_map(loader: PluginLoader | SyncPluginLoader) -> dict[str, object]:
    return {item.plugin_key: item for item in loader.discover()}


def plugin_out(item: PluginDefinition | SyncPluginDefinition, descriptors: dict[str, object] | None = None) -> PluginOut:
    config = item.config
    descriptor = (descriptors or {}).get(item.plugin_key)
    return PluginOut(
        id=item.id,
        plugin_key=item.plugin_key,
        module_name=item.module_name,
        source_type=item.source_type,
        version=item.version,
        installed=item.installed,
        discovered_at=item.discovered_at,
        enabled=bool(config.enabled) if config else False,
        priority=int(config.priority) if config else 0,
        runtime_status=config.runtime_status if config else None,
        last_checked_at=config.last_checked_at if config else None,
        last_error=config.last_error if config else None,
        config=json.loads(config.config_json) if config and config.config_json else {},
        config_fields=getattr(descriptor, 'config_fields', []),
        default_task_config=json.loads(config.default_task_config_json) if config and config.default_task_config_json else {},
        task_config_fields=getattr(descriptor, 'task_config_fields', []),
    )
