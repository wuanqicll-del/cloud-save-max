from __future__ import annotations

import logging
import os
import posixpath
import secrets
import shutil
import threading
import time
from pathlib import Path
from typing import Callable

from app.core.errors import bad_request
from app.extensions.runtime.execution_log import ExecutionLog
from app.services.sync.paths import sync_root_path

from .endpoints import Endpoint, FileMeta, Strategy, _join_openlist, _norm_rel, _resolve_local_path

logger = logging.getLogger(__package__)


def _tmp_name(name: str) -> str:
    token = secrets.token_hex(4)
    return f".{str(name)}.sync_tmp_{token}"


def copy_between(
    client,
    src: Endpoint,
    dst: Endpoint,
    src_rel: str,
    dst_rel: str,
    *,
    strategy: Strategy,
    dst_exists: bool | None = None,
    expected_size: int | None = None,
    on_chunk: Callable[[int], None] | None = None,
) -> str:
    src_rel = _norm_rel(src_rel)
    dst_rel = _norm_rel(dst_rel)
    if src.type == "local" and dst.type == "openlist":
        return _copy_local_to_openlist(
            client,
            src.path,
            dst.path,
            src_rel,
            dst_rel,
            strategy=strategy,
            dst_exists=dst_exists,
            on_chunk=on_chunk,
        )
    if src.type == "openlist" and dst.type == "local":
        return _copy_openlist_to_local(client, src.path, dst.path, src_rel, dst_rel, strategy=strategy,
                                       expected_size=expected_size, on_chunk=on_chunk)
    if src.type == "local" and dst.type == "local":
        return _copy_local_to_local(src.path, dst.path, src_rel, dst_rel, strategy=strategy, on_chunk=on_chunk)
    if src.type == "openlist" and dst.type == "openlist":
        return _copy_openlist_to_openlist(
            client,
            src.path,
            dst.path,
            src_rel,
            dst_rel,
            strategy=strategy,
            dst_exists=dst_exists,
            on_chunk=on_chunk,
        )
    raise bad_request("SYNC_COPY_UNSUPPORTED", "不支持的复制方向")


def _replace_openlist_file(client, tmp_abs: str, dst_name: str) -> None:
    # A driver that rejects overwrite must not cause the original to be removed.
    try:
        client.fs_rename(tmp_abs, dst_name, overwrite=True)
    except Exception:
        try:
            client.fs_remove(posixpath.dirname(tmp_abs), [posixpath.basename(tmp_abs)], allow_retry=False)
        except Exception:
            logger.warning('OpenList 临时文件清理失败')
        raise


def _copy_local_to_openlist(
    client,
    local_base: str,
    openlist_base: str,
    src_rel: str,
    dst_rel: str,
    *,
    strategy: Strategy,
    dst_exists: bool | None = None,
    on_chunk: Callable[[int], None] | None = None,
) -> str:
    root = sync_root_path()
    base = _resolve_local_path(root, local_base)
    src_path = _resolve_local_path(base, src_rel)
    if not src_path.exists() or not src_path.is_file():
        return "skipped"
    _ensure_openlist_dirs(client, openlist_base, dst_rel)
    dst_abs = _join_openlist(openlist_base, dst_rel)
    dst_dir = posixpath.dirname(dst_abs) or "/"
    dst_name = posixpath.basename(dst_abs)
    use_tmp = bool(strategy.overwrite and dst_exists)
    tmp_abs = ""
    if use_tmp:
        tmp_abs = posixpath.normpath(posixpath.join(dst_dir, _tmp_name(dst_name)))
    upload_abs = tmp_abs if use_tmp else dst_abs
    with src_path.open("rb") as f:
        if on_chunk:
            class _CountingReader:
                def __init__(self, fp):
                    self._fp = fp

                def read(self, n: int = -1):
                    data = self._fp.read(n)
                    if data:
                        on_chunk(len(data))
                    return data

                def __getattr__(self, name: str):
                    return getattr(self._fp, name)

            client.fs_put(upload_abs, _CountingReader(f), content_length=int(src_path.stat().st_size))
        else:
            client.fs_put(upload_abs, f, content_length=int(src_path.stat().st_size))
    if use_tmp and tmp_abs:
        _replace_openlist_file(client, tmp_abs, dst_name)
    if strategy.request_interval_seconds > 0:
        time.sleep(strategy.request_interval_seconds)
    return "success"


def _write_local(dst: Path, strategy: Strategy, size: int | None, write: Callable[[Path], None]) -> str:
    if dst.exists() and not strategy.overwrite:
        return 'skipped'
    dst.parent.mkdir(parents=True, exist_ok=True)
    # Keep partial downloads out of the next scan's same-name checks.
    tmp = dst.with_name(_tmp_name('copy'))
    try:
        write(tmp)
        if size is not None and size > 0 and tmp.stat().st_size != size:
            raise RuntimeError('传输后文件大小不符')
        if dst.exists() and not strategy.overwrite:
            return 'skipped'
        os.replace(tmp, dst)
        return 'success'
    finally:
        tmp.unlink(missing_ok=True)


def _copy_openlist_to_local(
    client,
    openlist_base: str,
    local_base: str,
    src_rel: str,
    dst_rel: str,
    *,
    strategy: Strategy,
    expected_size: int | None,
    on_chunk: Callable[[int], None] | None = None,
) -> str:
    root = sync_root_path()
    base = _resolve_local_path(root, local_base)
    dst_path = _resolve_local_path(base, dst_rel)
    src_abs = _join_openlist(openlist_base, src_rel)

    def download(tmp: Path) -> None:
        client.download_by_path(src_abs, dst_path=tmp, on_chunk=on_chunk)

    result = _write_local(dst_path, strategy, expected_size, download)
    if strategy.request_interval_seconds > 0:
        time.sleep(strategy.request_interval_seconds)
    return result


def _copy_local_to_local(
    src_base: str,
    dst_base: str,
    src_rel: str,
    dst_rel: str,
    *,
    strategy: Strategy,
    on_chunk: Callable[[int], None] | None = None,
) -> str:
    root = sync_root_path()
    src_root = _resolve_local_path(root, src_base)
    dst_root = _resolve_local_path(root, dst_base)
    src_path = _resolve_local_path(src_root, src_rel)
    dst_path = _resolve_local_path(dst_root, dst_rel)
    if not src_path.exists() or not src_path.is_file():
        return "skipped"

    def copy(tmp_path: Path) -> None:
        with src_path.open("rb") as rf, tmp_path.open("wb") as wf:
            while True:
                chunk = rf.read(1024 * 1024)
                if not chunk:
                    break
                wf.write(chunk)
                if on_chunk:
                    on_chunk(len(chunk))
        shutil.copystat(src_path, tmp_path)

    return _write_local(dst_path, strategy, src_path.stat().st_size, copy)


def _copy_openlist_to_openlist(
    client,
    src_base: str,
    dst_base: str,
    src_rel: str,
    dst_rel: str,
    *,
    strategy: Strategy,
    dst_exists: bool | None = None,
    on_chunk: Callable[[int], None] | None = None,
) -> str:
    root = sync_root_path()
    tmp_dir = root / ".tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = (tmp_dir / f"{int(time.time() * 1000)}-{threading.get_ident()}").with_suffix(".bin")
    try:
        src_abs = _join_openlist(src_base, src_rel)
        client.download_by_path(src_abs, dst_path=tmp_path, on_chunk=on_chunk)
        _ensure_openlist_dirs(client, dst_base, dst_rel)
        dst_abs = _join_openlist(dst_base, dst_rel)
        dst_dir = posixpath.dirname(dst_abs) or "/"
        dst_name = posixpath.basename(dst_abs)
        use_tmp = bool(strategy.overwrite and dst_exists)
        tmp_abs = ""
        if use_tmp:
            tmp_abs = posixpath.normpath(posixpath.join(dst_dir, _tmp_name(dst_name)))
        upload_abs = tmp_abs if use_tmp else dst_abs
        with tmp_path.open("rb") as f:
            client.fs_put(upload_abs, f, content_length=int(tmp_path.stat().st_size))
        if use_tmp and tmp_abs:
            _replace_openlist_file(client, tmp_abs, dst_name)
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass
    return "success"


def delete_at(client, dst: Endpoint, dst_rel: str, *, expected: FileMeta | None = None) -> str:
    dst_rel = _norm_rel(dst_rel)
    if dst.type == "openlist":
        abs_path = _join_openlist(dst.path, dst_rel)
        dir_path = posixpath.dirname(abs_path) or "/"
        name = posixpath.basename(abs_path)
        client.fs_remove(dir_path, [name])
        return "success"
    if dst.type == "local":
        root = sync_root_path()
        base = _resolve_local_path(root, dst.path)
        p = _resolve_local_path(base, dst_rel)
        if p.exists() and p.is_file():
            if expected is not None:
                st = p.stat()
                if p != base / dst_rel or expected != FileMeta(False, st.st_size, st.st_mtime):
                    raise RuntimeError('源文件已变化')
            p.unlink()
            return "success"
        return "skipped"
    raise bad_request("SYNC_DELETE_UNSUPPORTED", "不支持的删除方向")


def _ensure_openlist_dirs(client, openlist_base: str, rel: str) -> None:
    rel = _norm_rel(rel)
    parent = posixpath.dirname(rel)
    if not parent or parent == ".":
        return
    parts = [p for p in parent.split("/") if p]
    cur = str(openlist_base or "").strip() or "/"
    cur = "/" + cur.lstrip("/")
    cur = posixpath.normpath(cur)
    for p in parts:
        cur = posixpath.normpath(posixpath.join(cur, p))
        try:
            client.request_json("POST", "/api/fs/mkdir", json={"path": cur}, ensure_success=False)
        except Exception:
            pass


def ensure_openlist_abs_dir(client, abs_dir: str, *, log: ExecutionLog | None = None) -> None:
    abs_dir = str(abs_dir or "").strip() or "/"
    abs_dir = "/" + abs_dir.lstrip("/")
    abs_dir = posixpath.normpath(abs_dir)
    if abs_dir in {"/", "."}:
        return
    parts = [p for p in abs_dir.split("/") if p]
    cur = "/"
    for p in parts:
        cur = posixpath.normpath(posixpath.join(cur, p))
        try:
            resp = client.request_json("POST", "/api/fs/mkdir", json={"path": cur}, ensure_success=False)
            code = resp.get("code") if isinstance(resp, dict) else None
            if code is not None and str(code) != "200" and log is not None:
                log.line(f"openlist mkdir non-200: path={cur} code={code} message={str(resp.get('message') or '')}")
        except Exception as e:
            if log is not None:
                log.line(
                    f"openlist mkdir exception: path={cur} err={str(e).strip() or type(e).__name__} "
                    f"http_status={getattr(e, 'http_status', None)} api_code={getattr(e, 'api_code', None)} api_message={getattr(e, 'api_message', None)}"
                )
