from __future__ import annotations

import posixpath
from typing import Any, Literal

from app.thirdparty.openlist_client import OpenListClient


def _entries(response: Any) -> list[Any]:
    if not isinstance(response, dict):
        return []
    for data in (response.get("data"), response):
        if not isinstance(data, dict):
            continue
        items = data.get("content") or data.get("items") or data.get("list") or data.get("files")
        if items is not None:
            return items if isinstance(items, list) else []
    return []


def _is_directory(item: dict[str, Any], *, telegram: bool) -> bool:
    if item.get("is_dir") is not None:
        return bool(item["is_dir"])
    if not telegram and item.get("isDir") is not None:
        return bool(item["isDir"])
    if item.get("isdir") is not None:
        return str(item["isdir"]) in ("1", "true", "True")
    if item.get("dir") is not None:
        return bool(item["dir"])

    # Telegram historically gives a folder kind precedence over a conflicting type.
    folder_kind = item.get("kind") in ("folder", "dir", "directory")
    if telegram and folder_kind:
        return True
    if item.get("type") in ("folder", "dir"):
        return True
    if item.get("type") == "file":
        return False
    if telegram:
        return str(item.get("file_type")) in ("0", "dir", "folder")
    return folder_kind


def _browse_item(item: dict[str, Any], directory: str, *, telegram: bool) -> dict[str, Any] | None:
    name = str(item.get("name") or item.get("file_name") or item.get("fileName") or item.get("title") or "").strip()
    if not name or name in {".", ".."}:
        return None
    updated = item.get("updated_at") or item.get("modified_at") or item.get("mtime")
    if not telegram:
        updated = updated or item.get("updatedAt")
    try:
        size = int(item["size"]) if item.get("size") is not None else None
    except Exception:
        size = None
    return {
        "name": name,
        "path": posixpath.join(directory, name),
        "is_dir": _is_directory(item, telegram=telegram),
        "updated_at": updated,
        "size": size,
    }


def browse_openlist(
    client: OpenListClient,
    path: str,
    *,
    max_items: int,
    refresh: bool,
    profile: Literal["web", "telegram"],
) -> dict[str, Any]:
    """Read the first page for a directory picker, not a complete sync inventory."""
    directory = "/" + posixpath.normpath(str(path or "").strip() or "/").lstrip("/")
    segments = [part for part in directory.split("/") if part]
    paths = [{"name": name, "path": "/" + "/".join(segments[: i + 1])} for i, name in enumerate(segments)]
    try:
        limit = int(max_items)
        response = client.fs_list(directory, refresh=refresh, page=1, per_page=limit)
    except Exception:
        return {"dir_path": directory, "exists": False, "items": [], "paths": paths}

    items = []
    for raw in _entries(response)[:limit]:
        if isinstance(raw, dict):
            item = _browse_item(raw, directory, telegram=profile == "telegram")
            if item is not None:
                items.append(item)
    items.sort(key=lambda item: (not item["is_dir"], item["name"].lower()))
    return {"dir_path": directory, "exists": True, "items": items, "paths": paths}
