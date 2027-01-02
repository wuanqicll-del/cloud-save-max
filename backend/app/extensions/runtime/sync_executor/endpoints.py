from __future__ import annotations

import posixpath
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.core.errors import bad_request
from app.services.sync.paths import join_openlist as _join_openlist, normalize_relative as _norm_rel


EndpointType = Literal["local", "openlist"]


@dataclass(frozen=True, slots=True)
class FileMeta:
    is_dir: bool
    size: int
    modified_at: float


@dataclass(frozen=True, slots=True)
class Endpoint:
    type: EndpointType
    path: str


@dataclass(frozen=True, slots=True)
class Strategy:
    overwrite: bool
    one_way_delete_extras: bool
    force_refresh: bool
    concurrency: int
    request_interval_seconds: float
    openlist_copy_batch_size: int
    delete_source_after_success: bool = False


@dataclass(frozen=True, slots=True)
class SyncSpec:
    source: Endpoint
    target: Endpoint
    mode: str
    strategy: Strategy
    manifest: dict | None


def _resolve_local_path(base: Path, rel: str) -> Path:
    rel = _norm_rel(rel)
    full = (base / rel).resolve()
    base_resolved = base.resolve()
    try:
        full.relative_to(base_resolved)
    except Exception:
        raise bad_request("SYNC_LOCAL_PATH_FORBIDDEN", "本地路径不允许")
    return full


def display_path(ep: Endpoint, rel: str) -> str:
    rel = _norm_rel(rel)
    if ep.type == "openlist":
        return _join_openlist(ep.path, rel)
    base = _norm_rel(ep.path)
    if base:
        return posixpath.normpath(posixpath.join("data/sync", base, rel))
    return posixpath.normpath(posixpath.join("data/sync", rel))
