"""Guangya envelope decoding, status interpretation and value conversion."""
from __future__ import annotations

from typing import Any


def _deep_get(payload: Any, *keys: str) -> Any:
    if not isinstance(payload, dict):
        return None
    for key in keys:
        if key in payload and payload.get(key) is not None:
            return payload.get(key)
    return None


def _extract_message(payload: Any, default: str = "") -> str:
    if isinstance(payload, dict):
        for key in ("message", "msg", "errorMessage", "error_message", "detail"):
            value = payload.get(key)
            if value is not None and str(value).strip():
                return str(value).strip()
    return default


def _extract_data(payload: Any) -> Any:
    if isinstance(payload, dict) and "data" in payload:
        return payload.get("data")
    return payload


def _extract_items(payload: Any) -> list[dict[str, Any]]:
    data = _extract_data(payload)
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if not isinstance(data, dict):
        return []
    for key in ("list", "items", "records", "rows", "fileList", "files"):
        value = data.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    for key in ("list", "items", "records", "rows"):
        value = payload.get(key) if isinstance(payload, dict) else None
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return []


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "folder", "dir", "directory"}


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _clean_text(value: Any) -> str:
    return str(value or "").strip()


def _is_success(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return bool(payload)
    if payload.get("success") is True:
        return True
    if payload.get("ok") is True:
        return True
    for key in ("msg", "message"):
        value = payload.get(key)
        if str(value or "").strip().lower() == "success":
            return True
    for key in ("code", "status", "result"):
        if key not in payload:
            continue
        value = payload.get(key)
        if isinstance(value, (int, float)) and int(value) in (0, 200):
            return True
        if str(value).strip().lower() in {"0", "200", "ok", "success"}:
            return True
    if "data" in payload and payload.get("data") is not None and not _extract_message(payload):
        return True
    return False


def _has_explicit_failure(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    for key in ("code", "status", "result"):
        if key not in payload:
            continue
        value = payload.get(key)
        if isinstance(value, (int, float)):
            if int(value) not in (0, 200):
                return True
            continue
        text = str(value or "").strip().lower()
        if text and text not in {"0", "200", "ok", "success", "true"}:
            return True
    return False
