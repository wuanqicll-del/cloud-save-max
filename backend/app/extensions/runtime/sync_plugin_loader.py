from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.extensions.runtime.plugin_loader import _PluginDiscovery
from app.models.sync_plugin_config import SyncPluginConfig
from app.models.sync_plugin_definition import SyncPluginDefinition
from app.services.plugins.catalog import sync_definitions


@dataclass(slots=True)
class SyncPluginDescriptor:
    plugin_key: str
    module_name: str
    source_type: str
    version: str | None
    default_config: dict[str, Any]
    default_task_config: dict[str, Any]
    config_fields: list[dict[str, Any]]
    task_config_fields: list[dict[str, Any]]
    plugin_class: type | None


class SyncPluginLoader(_PluginDiscovery):
    def __init__(self) -> None:
        self.plugins_dir = Path(__file__).resolve().parents[1] / "sync_plugins"

    def _discover_module_names(self) -> list[tuple[str, str]]:
        if not self.plugins_dir.exists():
            return []
        return super()._discover_module_names()

    def discover(self) -> list[SyncPluginDescriptor]:
        return self._discover("app.extensions.sync_plugins", SyncPluginDescriptor)

    def _build_field_descriptors(self, config: dict[str, Any], comments: dict[str, str]) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for key, value in config.items():
            description = comments.get(key, "").strip()
            if not description and str(key).lower().startswith("tips") and isinstance(value, str):
                description = value.strip()
            items.append(
                {
                    "key": str(key),
                    "default": value,
                    "description": description,
                    "input_type": self._infer_input_type(key, value),
                    "secret": self._is_secret_field(key),
                }
            )
        return items


def sync_sync_plugin_definitions(db: Session) -> list[SyncPluginDefinition]:
    return sync_definitions(db, SyncPluginLoader().discover(), SyncPluginDefinition, SyncPluginConfig)
