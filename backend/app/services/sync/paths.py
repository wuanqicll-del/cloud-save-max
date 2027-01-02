"""Shared endpoint validation, local directory picker and deletion boundaries."""
from __future__ import annotations

import posixpath
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.core.errors import bad_request

if TYPE_CHECKING:
    from app.models.sync_task import SyncTask


def sync_root_path() -> Path:
    backend_dir = Path(__file__).resolve().parents[3]
    return backend_dir / "data" / "sync"


def normalize_relative(p: str) -> str:
    """Normalize a listing entry without treating it as a validated endpoint."""
    p = str(p or "").replace("\\", "/").strip().lstrip("/")
    normalized = posixpath.normpath(p)
    return "" if normalized == "." else normalized


def join_openlist(root: str, rel: str) -> str:
    root = str(root or "").strip() or "/"
    if not root.startswith("/"):
        root = "/" + root
    root = posixpath.normpath(root)
    rel = normalize_relative(rel)
    return posixpath.normpath(posixpath.join(root, rel)) if rel else root


def validate_local_relative(path: str) -> str:
    path = str(path or "").strip().replace("\\", "/").lstrip("/")
    if not path or path in {".", ".."}:
        raise bad_request("SYNC_LOCAL_PATH_INVALID", "本地路径无效")
    norm = posixpath.normpath(path)
    if norm.startswith("../") or norm == "..":
        raise bad_request("SYNC_LOCAL_PATH_FORBIDDEN", "本地路径不允许")
    return norm


def local_sync_root() -> Path:
    root = sync_root_path()
    root.mkdir(parents=True, exist_ok=True)
    return root


def validate_endpoint(endpoint: dict[str, Any]) -> tuple[str, str]:
    tp = str(endpoint.get("type") or "").strip().lower()
    path = endpoint.get("path")
    if tp not in {"local", "openlist"}:
        raise bad_request("SYNC_ENDPOINT_INVALID", "无效的同步端点类型")
    if tp == "local":
        local_sync_root()
        return tp, validate_local_relative(path)
    path = str(path or "").strip()
    if not path:
        raise bad_request("SYNC_OPENLIST_PATH_INVALID", "OpenList 路径不能为空")
    return tp, path


def validate_sync_deletions(task: SyncTask, *, delete_source: bool, delete_extras: bool) -> None:
    if delete_source and (task.mode != 'one_way' or delete_extras):
        raise bad_request('SYNC_CLEANUP_CONFLICT', '删除源文件仅支持单向同步，不能同时删除目标端多余文件')
    if not delete_source and not (task.mode == 'one_way' and delete_extras):
        return
    if task.source_type != task.target_type:
        return
    paths = [posixpath.normpath('/' + p.replace('\\', '/').lstrip('/')) for p in (task.source_path, task.target_path)]
    if task.source_type == 'local':
        paths = [str((sync_root_path() / p.lstrip('/')).resolve()) for p in paths]
    else:
        paths = [p.casefold() for p in paths]
    if posixpath.commonpath(paths) in paths:
        if delete_extras:
            raise bad_request('SYNC_MIRROR_OVERLAP', '删除目标端多余文件时，源目录和目标目录不能相同或互相包含')
        raise bad_request('SYNC_CLEANUP_OVERLAP', '删除源文件时，源目录和目标目录不能相同或互相包含')


def browse_local_dir(dir_path: str) -> tuple[str, bool, list[dict[str, object]], list[dict[str, str]]]:
    root = local_sync_root()
    raw = str(dir_path or "").strip().replace("\\", "/").lstrip("/")
    if not raw:
        base = root
        rel = ""
    else:
        rel = validate_local_relative(raw)
        base = root / rel

    segments = [s for s in rel.split("/") if s]
    paths: list[dict[str, str]] = []
    for i, name in enumerate(segments):
        p = "/".join(segments[: i + 1])
        paths.append({"name": name, "path": p})

    if not base.exists() or not base.is_dir():
        return rel, False, [], paths

    items: list[dict[str, object]] = []
    for it in sorted(base.iterdir(), key=lambda p: p.name.lower()):
        try:
            st = it.stat()
        except Exception:
            st = None
        is_dir = it.is_dir()
        items.append(
            {
                "name": it.name,
                "path": (f"{rel}/{it.name}".lstrip("/") if rel else it.name),
                "is_dir": is_dir,
                "updated_at": int(st.st_mtime) if st is not None else None,
                "size": int(st.st_size) if (st is not None and not is_dir) else None,
            }
        )
    return rel, True, items, paths
