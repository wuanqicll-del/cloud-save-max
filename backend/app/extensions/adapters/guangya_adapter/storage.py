"""Guangya storage session and item mapping shared by public and private listings."""
from __future__ import annotations

from typing import Any

from app.extensions.adapters.base_adapter import BaseCloudDriveAdapter

from .client import GuangyaClientLite
from .responses import (
    _deep_get,
    _extract_message,
    _extract_data,
    _to_bool,
    _to_int,
    _clean_text,
    _is_success,
)


class GuangyaStorage(BaseCloudDriveAdapter):
    def __init__(
        self,
        cookie: str = "",
        index: int = 0,
        config: dict | None = None,
        account_name: str = "",
        no_login: bool = False,
    ):
        super().__init__(cookie, index, config=config, no_login=no_login)
        self._account_name = _clean_text(account_name) or f"光鸭用户{self.index}"
        self._auth_state: dict[str, Any] | None = None
        self._client = GuangyaClientLite(
            access_token=_clean_text(self.config.get("access_token")),
            refresh_token=_clean_text(self.config.get("refresh_token")),
            device_id=_clean_text(self.config.get("device_id")),
        )
        self.config["device_id"] = self._client.device_id
        self.cookie = self.serialize_config(self.config)

    def _normalize_root_parent_id(self, fid: str | None) -> str | None:
        if _clean_text(fid) in {"", "0", "/", "root"}:
            return None
        return _clean_text(fid)

    def _normalize_output_fid(self, fid: Any) -> str:
        value = _clean_text(fid)
        return value or "0"

    def _pick_item_id(self, item: dict[str, Any]) -> str:
        return self._normalize_output_fid(
            _deep_get(item, "fid", "fileId", "id", "resId")
            or _deep_get(_extract_data(item), "fid", "fileId", "id", "resId")
        )

    def _pick_parent_id(self, item: dict[str, Any]) -> str:
        return self._normalize_output_fid(
            _deep_get(item, "parentId", "pdir_fid", "parent_id")
            or _deep_get(_extract_data(item), "parentId", "pdir_fid", "parent_id")
        )

    def _pick_name(self, item: dict[str, Any]) -> str:
        value = _deep_get(item, "file_name", "fileName", "name", "title")
        if value is None:
            value = _deep_get(_extract_data(item), "file_name", "fileName", "name", "title")
        return _clean_text(value)

    def _pick_size(self, item: dict[str, Any]) -> int:
        value = _deep_get(item, "size", "fileSize", "file_size")
        if value is None:
            value = _deep_get(_extract_data(item), "size", "fileSize", "file_size")
        return _to_int(value, 0)

    def _pick_updated_at(self, item: dict[str, Any]) -> int:
        value = _deep_get(item, "updated_at", "updateTime", "updatedAt", "lastOpTime", "utime", "mtime", "createTime", "createdAt", "ctime")
        if value is None:
            value = _deep_get(_extract_data(item), "updated_at", "updateTime", "updatedAt", "lastOpTime", "utime", "mtime", "createTime", "createdAt", "ctime")
        if value is None:
            return 0
        if isinstance(value, (int, float)):
            return int(value)
        text = _clean_text(value)
        if text.isdigit():
            return int(text)
        return 0

    def _pick_is_dir(self, item: dict[str, Any]) -> bool:
        candidates = [
            _deep_get(item, "dir", "isDir", "isFolder", "folder"),
            _deep_get(_extract_data(item), "dir", "isDir", "isFolder", "folder"),
        ]
        for value in candidates:
            if value is not None:
                return _to_bool(value)
        file_type = _deep_get(item, "fileType", "type")
        if file_type is None:
            file_type = _deep_get(_extract_data(item), "fileType", "type")
        if str(file_type).strip().lower() in {"0", "dir", "folder", "directory"}:
            return True
        res_type = _deep_get(item, "resType")
        if res_type is None:
            res_type = _deep_get(_extract_data(item), "resType")
        return str(res_type).strip().lower() in {"2", "dir", "folder", "directory"}

    def _extract_task_id(self, payload: Any) -> str:
        data = _extract_data(payload)
        if isinstance(data, dict):
            value = _deep_get(data, "taskId", "task_id", "id")
            if value:
                return _clean_text(value)
        if isinstance(payload, dict):
            value = _deep_get(payload, "taskId", "task_id", "id")
            if value:
                return _clean_text(value)
        return ""

    def _raise_if_failed(self, payload: dict[str, Any], default_message: str) -> None:
        if _is_success(payload):
            return
        raise RuntimeError(_extract_message(payload, default_message))
