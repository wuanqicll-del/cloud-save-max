from __future__ import annotations

import posixpath
from typing import Any

from app.core.errors import bad_request

from .endpoints import Endpoint, FileMeta, Strategy, SyncSpec, _norm_rel, display_path


def _same_meta(a: FileMeta | None, b: FileMeta | None) -> bool:
    if a is None or b is None:
        return False
    if a.is_dir != b.is_dir:
        return False
    if a.is_dir:
        return True
    return int(a.size) == int(b.size) and int(a.modified_at) == int(b.modified_at)


def _conflict_path(rel: str, ts: str) -> str:
    rel = _norm_rel(rel)
    base, ext = posixpath.splitext(rel)
    return f"{base}(conflict-{ts}){ext}"


def build_actions(
    spec: SyncSpec,
    source_map: dict[str, FileMeta],
    target_map: dict[str, FileMeta],
    *,
    baseline: tuple[dict[str, FileMeta], dict[str, FileMeta]] | None = None,
    conflict_stamp: str = "",
) -> list[dict[str, Any]]:
    source, target = spec.source, spec.target
    if spec.mode == "one_way":
        actions = _build_one_way_actions(source, target, spec.strategy, source_map, target_map)
    elif spec.mode == "two_way" and baseline is not None:
        actions = _build_two_way_actions(source, target, source_map, target_map, baseline, conflict_stamp)
    else:
        raise bad_request("SYNC_MODE_INVALID", "无效的同步模式")

    for action in actions:
        if action["kind"] == "copy":
            files = source_map if action["src"] == source else target_map
            meta = files.get(_norm_rel(action["src_rel"]))
            if meta is not None and not meta.is_dir:
                try:
                    action["_size"] = int(meta.size)
                except (TypeError, ValueError, OverflowError):
                    continue
    return actions


def _copy_action(src: Endpoint, dst: Endpoint, rel: str, existing: FileMeta | None) -> dict[str, Any]:
    return {
        "kind": "copy", "src": src, "dst": dst, "src_rel": rel, "dst_rel": rel,
        "dst_exists": existing is not None and not existing.is_dir,
    }


def _skip_reason(meta: FileMeta, target: FileMeta | None, strategy: Strategy) -> str | None:
    if target is None or target.is_dir:
        return None
    if not strategy.overwrite:
        return "exists"
    if _same_meta(meta, target):
        return "up_to_date"
    return None


def _build_one_way_actions(
    source: Endpoint,
    target: Endpoint,
    strategy: Strategy,
    source_map: dict[str, FileMeta],
    target_map: dict[str, FileMeta],
) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    for rel, meta in source_map.items():
        if meta.is_dir:
            continue
        tmeta = target_map.get(rel)
        if _skip_reason(meta, tmeta, strategy) is None:
            actions.append(_copy_action(source, target, rel, tmeta))
    if strategy.one_way_delete_extras:
        for rel, meta in target_map.items():
            if meta.is_dir:
                continue
            if rel not in source_map:
                actions.append({"kind": "delete", "dst": target, "dst_rel": rel})
    return actions


def _build_two_way_actions(
    source: Endpoint,
    target: Endpoint,
    source_map: dict[str, FileMeta],
    target_map: dict[str, FileMeta],
    baseline: tuple[dict[str, FileMeta], dict[str, FileMeta]],
    ts: str,
) -> list[dict[str, Any]]:
    base_src, base_dst = baseline
    actions: list[dict[str, Any]] = []

    def add_conflict(rel: str) -> None:
        conflict_rel = _conflict_path(rel, ts)
        for src, dst, files in ((source, target, target_map), (target, source, source_map)):
            existing = files.get(conflict_rel)
            actions.append({
                "kind": "copy", "src": src, "dst": dst, "src_rel": rel, "dst_rel": conflict_rel,
                "conflict": True, "dst_exists": bool(existing and not existing.is_dir),
            })

    if not base_src and not base_dst:
        rels = {rel for rel, meta in source_map.items() if not meta.is_dir}
        rels.update(rel for rel, meta in target_map.items() if not meta.is_dir)
        for rel in sorted(rels):
            s_meta = source_map.get(rel)
            t_meta = target_map.get(rel)
            if s_meta is not None and (t_meta is None or t_meta.is_dir):
                actions.append(_copy_action(source, target, rel, t_meta))
            elif t_meta is not None and (s_meta is None or s_meta.is_dir):
                actions.append(_copy_action(target, source, rel, s_meta))
            elif not _same_meta(s_meta, t_meta):
                add_conflict(rel)
        return actions

    changed_src = {
        rel for rel, meta in source_map.items() if not meta.is_dir and not _same_meta(meta, base_src.get(rel))
    }
    changed_dst = {
        rel for rel, meta in target_map.items() if not meta.is_dir and not _same_meta(meta, base_dst.get(rel))
    }

    for rel in sorted(changed_src | changed_dst):
        if rel in changed_src and rel in changed_dst:
            add_conflict(rel)
        elif rel in changed_src:
            actions.append(_copy_action(source, target, rel, target_map.get(rel)))
        else:
            actions.append(_copy_action(target, source, rel, source_map.get(rel)))
    return actions


def initial_file_rows(
    spec: SyncSpec,
    actions: list[dict[str, Any]],
    source_map: dict[str, FileMeta],
    target_map: dict[str, FileMeta],
) -> dict[str, dict[str, Any]]:
    target, strategy, manifest = spec.target, spec.strategy, spec.manifest
    file_rows: dict[str, dict[str, Any]] = {}
    if spec.mode == "one_way":
        if manifest is not None:
            for rel, size in manifest.items():
                dest = target_map.get(rel)
                if rel not in source_map and dest and not dest.is_dir and size and dest.size == size:
                    file_rows[display_path(target, rel)] = dict(action='copy', size=size, status='skipped',
                                                               message='目标已核验，源已清理或变化')
        for rel, meta in source_map.items():
            if meta.is_dir:
                continue
            p = display_path(target, rel)
            if not p:
                continue
            tmeta = target_map.get(rel)
            message = _skip_reason(meta, tmeta, strategy)
            if message == "exists" and manifest is not None and tmeta.size != meta.size:
                raise RuntimeError(f'目标同名文件大小不符，已停止：{rel}')
            status = "skipped" if message else "pending"
            file_rows[p] = {"action": "copy", "size": int(meta.size), "status": status, "message": message}

        if strategy.one_way_delete_extras:
            for rel, meta in target_map.items():
                if meta.is_dir:
                    continue
                if rel in source_map:
                    continue
                p = display_path(target, rel)
                if not p:
                    continue
                file_rows[p] = {"action": "delete", "size": int(meta.size), "status": "pending", "message": None}
    else:
        for a in actions:
            kind = str(a.get("kind") or "")
            if kind not in {"copy", "delete"}:
                continue
            dst: Endpoint = a["dst"]
            dst_rel = str(a.get("dst_rel") or "")
            p = display_path(dst, dst_rel)
            if not p:
                continue
            size = a.get("_size") if kind == "copy" else None
            if p not in file_rows:
                file_rows[p] = {"action": kind, "size": size, "status": "pending", "message": None}
    return file_rows


def split_actions(actions: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    local_actions: list[dict[str, Any]] = []
    server_actions: list[dict[str, Any]] = []
    for a in actions:
        src = a.get("src")
        dst = a.get("dst")
        if a.get("kind") == "delete":
            if isinstance(dst, Endpoint) and dst.type == "openlist":
                server_actions.append(a)
            else:
                local_actions.append(a)
            continue
        if a.get("kind") == "copy":
            src_rel = str(a.get("src_rel") or "")
            dst_rel = str(a.get("dst_rel") or "")
            if (
                isinstance(src, Endpoint)
                and isinstance(dst, Endpoint)
                and src.type == "openlist"
                and dst.type == "openlist"
                and _norm_rel(src_rel) == _norm_rel(dst_rel)
            ):
                server_actions.append(a)
            else:
                local_actions.append(a)
            continue
    return server_actions, local_actions
