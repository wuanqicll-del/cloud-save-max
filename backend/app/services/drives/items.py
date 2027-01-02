from __future__ import annotations

from typing import Any


Item = dict[str, Any]


def is_dir(payload: dict) -> bool:
    if payload.get("is_dir") is not None:
        return bool(payload.get("is_dir"))
    if payload.get("isdir") is not None:
        return str(payload.get("isdir")) in ("1", "true", "True")
    if payload.get("dir") is not None:
        return bool(payload.get("dir"))
    if payload.get("kind") in ("folder", "dir", "directory"):
        return True
    if payload.get("kind") in ("file",):
        return False
    if payload.get("type") in ("folder", "dir"):
        return True
    if payload.get("type") in ("file",):
        return False
    if payload.get("file_type") is not None:
        value = str(payload.get("file_type"))
        if value in ("0", "dir", "folder"):
            return True
        if value in ("1", "file"):
            return False
    return False


def item_name(payload: dict) -> str:
    return str(
        payload.get("file_name")
        or payload.get("server_filename")
        or payload.get("fileName")
        or payload.get("name")
        or payload.get("title")
        or payload.get("fid")
        or payload.get("fs_id")
        or ""
    )


def item_fid(payload: dict) -> str:
    return str(payload.get("fid") or payload.get("fs_id") or payload.get("file_id") or payload.get("id") or payload.get("fileId") or "")


def item_fid_token(payload: dict) -> str | None:
    value = payload.get("fid_token") or payload.get("share_fid_token") or payload.get("token")
    return None if value is None else str(value)


def updated_at(payload: dict):
    return payload.get("updated_at") or payload.get("update_time") or payload.get("mtime") or payload.get("modified_at")


def item_size(payload: dict) -> int | None:
    size = payload.get("size")
    if size is None:
        return None
    try:
        return int(size)
    except (TypeError, ValueError):
        return None


def source_item(raw: Item) -> Item:
    return dict(fid=item_fid(raw), file_name=item_name(raw), dir=is_dir(raw),
                size=item_size(raw), updated_at=updated_at(raw))


def children_count(payload: dict) -> int | None:
    for key in ("include_items", "children_count", "child_count", "child_cnt", "count", "cnt", "total"):
        if payload.get(key) is not None:
            try:
                return int(payload.get(key))
            except (TypeError, ValueError):
                pass
    file_count = None
    dir_count = None
    for key in ("file_count", "file_cnt", "files", "fileCount", "fileCnt", "sub_file_cnt", "subFileCount"):
        if payload.get(key) is not None:
            try:
                file_count = int(payload.get(key))
                break
            except (TypeError, ValueError):
                pass
    for key in ("dir_count", "dir_cnt", "dirs", "dirCount", "dirCnt", "sub_dir_cnt", "subDirCount"):
        if payload.get(key) is not None:
            try:
                dir_count = int(payload.get(key))
                break
            except (TypeError, ValueError):
                pass
    if file_count is None and dir_count is None:
        return None
    return int((file_count or 0) + (dir_count or 0))


def match_dir_fid(entries, path: str) -> str | None:
    if not entries:
        return None
    for item in entries:
        item_path = item.get("file_path") or item.get("path") or item.get("filePath")
        if item_path == path:
            break
    else:
        item = entries[0]
    return str(item["fid"]) if item and item.get("fid") else None
