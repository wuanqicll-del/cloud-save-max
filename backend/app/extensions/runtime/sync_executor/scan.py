from __future__ import annotations

import os
import posixpath
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import bad_request
from app.models.sync_file_snapshot import SyncFileSnapshot
from app.models.sync_task import SyncTask
from app.services.sync.paths import sync_root_path

from .endpoints import Endpoint, FileMeta, Strategy, SyncSpec, _join_openlist, _norm_rel, _resolve_local_path
from .lifecycle import _CancelChecker


def _parse_iso_ts(value: Any) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s:
        return 0.0
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def scan_openlist(
    client,
    root_path: str,
    *,
    refresh: bool,
    interval: float,
    cancel_checker: _CancelChecker | None,
    recursive: bool = True,
    manifest: dict | None = None,
    require_complete: bool = False,
) -> dict[str, FileMeta]:
    strict = require_complete or not recursive
    root_path = str(root_path or "").strip() or "/"
    root_path = "/" + root_path.lstrip("/")
    root_path = posixpath.normpath(root_path)

    out: dict[str, FileMeta] = {"": FileMeta(is_dir=True, size=0, modified_at=0.0)}
    stack: list[tuple[str, str]] = [(root_path, "")]
    while stack:
        if cancel_checker is not None:
            cancel_checker.raise_if_cancelled()
        abs_dir, rel_dir = stack.pop()
        directory_start = len(out)
        page = 1
        per_page = 100
        total = None
        while True:
            if cancel_checker is not None:
                cancel_checker.raise_if_cancelled()
            if interval > 0:
                time.sleep(interval)
            try:
                resp = client.fs_list(abs_dir, refresh=refresh, page=page, per_page=per_page)
            except Exception as exc:
                api_code = getattr(exc, "api_code", None)
                api_message = str(getattr(exc, "api_message", "") or "").strip()
                text = (api_message or str(exc) or "").lower()
                if str(api_code) in {"404", "500"} and ("object not found" in text or "failed get dir" in text):
                    raise bad_request("SYNC_OPENLIST_DIR_NOT_FOUND", f"OpenList 目录不存在: {abs_dir}") from exc
                raise
            data = resp.get("data") if isinstance(resp, dict) else None
            content = []
            if strict:
                if (not isinstance(data, dict) or str(resp.get('code')) != '200'
                        or not str(data.get('total')).isdecimal()):
                    raise RuntimeError('OpenList 未确认目录清单')
                count = int(data['total'])
                if total is not None and int(total) != count:
                    raise RuntimeError('OpenList 目录在扫描期间发生变化')
                content = data.get('content', data.get('items'))
                if not recursive and content is None and count == 0:
                    content = []
                if not isinstance(content, list) or (not content and count):
                    raise RuntimeError('OpenList 目录返回不完整')
                total = count
            elif isinstance(data, dict):
                content = data.get("content") or data.get("items") or []
                total = data.get("total") if total is None else total
            if not isinstance(content, list):
                content = []
            for item in content:
                if strict and (not isinstance(item, dict) or not str(item.get('name') or '').strip()):
                    raise RuntimeError('OpenList 目录条目无效')
                if not isinstance(item, dict):
                    continue
                if manifest is not None and item.get('name') not in manifest:
                    continue
                name = str(item.get("name") or "").strip()
                if not name:
                    continue
                is_dir = bool(item.get("is_dir") or item.get("isDir") or False)
                rel = _norm_rel(posixpath.join(rel_dir, name))
                if strict:
                    if name != item.get('name') or '/' in name or '\\' in name or name in ('.', '..') or rel in out:
                        raise RuntimeError('无法确认 OpenList 文件名')
                    if (item.get('is_dir', item.get('isDir')) is not is_dir
                            or not is_dir and item.get('size') in (None, '')):
                        raise RuntimeError('无法确认 OpenList 文件类型或大小')
                size = int(item.get("size") or 0)
                modified_at = _parse_iso_ts(
                    item.get("modified")
                    or item.get("updated")
                    or item.get("updated_at")
                    or item.get("updatedAt")
                    or item.get("created")
                    or item.get("created_at")
                    or item.get("createdAt")
                )
                out[rel] = FileMeta(is_dir=is_dir, size=size, modified_at=modified_at)
                if is_dir and recursive and manifest is None:
                    stack.append((_join_openlist(abs_dir, name), rel))
            if total is None:
                break
            try:
                if page * per_page >= int(total):
                    break
            except Exception:
                break
            page += 1
        if strict and len(out) - directory_start != total:
            raise RuntimeError('OpenList 目录数量不符')
    return out


def scan_local( base: Path, *, cancel_checker: _CancelChecker | None, manifest: dict | None = None,
                require_complete: bool = False) -> dict[str, FileMeta]:
    if not base.exists():
        if require_complete:
            raise RuntimeError('源目录不存在或无法访问，已停止同步')
        return {"": FileMeta(is_dir=True, size=0, modified_at=0.0)}
    if not base.is_dir():
        raise bad_request("SYNC_LOCAL_PATH_INVALID", "本地路径必须是目录")

    def scan_error(exc):
        raise exc

    out: dict[str, FileMeta] = {"": FileMeta(is_dir=True, size=0, modified_at=base.stat().st_mtime)}
    for root, dirs, files in os.walk(base, onerror=scan_error if require_complete else None):
        if cancel_checker is not None:
            cancel_checker.raise_if_cancelled()
        root_p = Path(root)
        rel_root = _norm_rel(root_p.relative_to(base).as_posix())
        if require_complete and any((root_p / name).is_symlink() for name in dirs):
            raise RuntimeError('源目录含无法完整扫描的符号链接，已停止同步')
        if require_complete and any(_norm_rel(name) != name for names in (dirs, files) for name in names):
            raise RuntimeError('无法准确匹配源目录中的文件名，已停止同步')
        if manifest is not None:
            for name in manifest.keys() & set(dirs):
                out[name] = FileMeta(is_dir=True, size=0, modified_at=0.0)
            dirs.clear()
            files = [name for name in files if name in manifest]
        for d in dirs:
            p = root_p / d
            rel = _norm_rel(posixpath.join(rel_root, d))
            try:
                st = p.stat()
                out[rel] = FileMeta(is_dir=True, size=0, modified_at=st.st_mtime)
            except Exception:
                if require_complete:
                    raise
                out[rel] = FileMeta(is_dir=True, size=0, modified_at=0.0)
        for f in files:
            p = root_p / f
            rel = _norm_rel(posixpath.join(rel_root, f))
            try:
                st = p.stat()
                out[rel] = FileMeta(is_dir=False, size=int(st.st_size), modified_at=float(st.st_mtime))
            except Exception:
                if require_complete:
                    raise
                out[rel] = FileMeta(is_dir=False, size=0, modified_at=0.0)
    return out


def cleanup_metadata(client, endpoint: Endpoint, parent: str, rels: list[str], strategy: Strategy) -> dict[str, FileMeta]:
    # Only refresh directories touched by confirmed copies, never read file contents.
    if endpoint.type == 'openlist':
        listing = scan_openlist(
            client, _join_openlist(endpoint.path, parent), refresh=True,
            interval=strategy.request_interval_seconds, cancel_checker=None, recursive=False,
        )
        return {rel: listing[posixpath.basename(rel)] for rel in rels if posixpath.basename(rel) in listing}
    base = _resolve_local_path(sync_root_path(), endpoint.path)
    result = {}
    for rel in rels:
        path = base / rel
        if path != _resolve_local_path(base, rel) or path.is_symlink():
            raise RuntimeError('不能清理符号链接')
        try:
            st = path.stat()
        except FileNotFoundError:
            continue
        result[rel] = FileMeta(not path.is_file(), st.st_size, st.st_mtime)
    return result


def load_baseline(db: Session, sync_task_id: int) -> tuple[dict[str, FileMeta], dict[str, FileMeta]]:
    rows = (
        db.execute(select(SyncFileSnapshot).where(SyncFileSnapshot.sync_task_id == sync_task_id))
        .scalars()
        .all()
    )
    src: dict[str, FileMeta] = {}
    dst: dict[str, FileMeta] = {}
    for row in rows:
        side = str(getattr(row, "side", "") or "").strip()
        rel = _norm_rel(getattr(row, "rel_path", "") or "")
        meta = FileMeta(
            is_dir=bool(getattr(row, "is_dir", False)),
            size=int(getattr(row, "size", 0) or 0),
            modified_at=float(getattr(row, "modified_at", 0.0) or 0.0),
        )
        if side == "source":
            src[rel] = meta
        elif side == "target":
            dst[rel] = meta
    return src, dst


def persist_snapshots(db: Session, sync_task_id: int, spec: SyncSpec,
                      source_map: dict[str, FileMeta], target_map: dict[str, FileMeta]) -> None:
    db.execute(delete(SyncFileSnapshot).where(SyncFileSnapshot.sync_task_id == sync_task_id))
    # Check after taking the SQLite write lock, not against the worker's cached task.
    if not db.scalar(select(SyncTask.id).where(
        SyncTask.id == sync_task_id, SyncTask.mode == spec.mode,
        SyncTask.source_type == spec.source.type, SyncTask.source_path == spec.source.path,
        SyncTask.target_type == spec.target.type, SyncTask.target_path == spec.target.path,
    )):
        return
    now = datetime.now()
    rows: list[SyncFileSnapshot] = []
    for side, mp in (("source", source_map), ("target", target_map)):
        for rel, meta in mp.items():
            rows.append(
                SyncFileSnapshot(
                    sync_task_id=sync_task_id,
                    side=side,
                    rel_path=_norm_rel(rel),
                    is_dir=bool(meta.is_dir),
                    size=int(meta.size),
                    modified_at=float(meta.modified_at),
                    hash=None,
                    created_at=now,
                )
            )
    db.add_all(rows)
    db.flush()
