from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from functools import partial
from typing import Any, Callable

from app.services.sync.paths import sync_root_path

from .endpoints import Endpoint, Strategy, _resolve_local_path, display_path
from .lifecycle import SyncCancelled, _CancelChecker, _now_ts
from .progress import SyncProgress
from .transfer import copy_between, delete_at


def _chunk_reporter(path: str, size, push_event: Callable) -> Callable[[int], None] | None:
    try:
        total = int(size) if size is not None else 0
    except Exception:
        total = 0
    if total <= 0:
        return None
    bytes_done = 0
    last_emit_ts = 0.0
    last_pct: float | None = None

    def _on_chunk(n: int) -> None:
        nonlocal bytes_done, last_emit_ts, last_pct
        try:
            bytes_done += int(n or 0)
        except Exception:
            return
        if bytes_done < 0:
            bytes_done = 0
        now = _now_ts()
        pct = (float(bytes_done) * 100.0) / float(total) if total > 0 else 0.0
        if pct < 0:
            pct = 0.0
        if pct > 100.0:
            pct = 100.0
        if last_pct is not None:
            if (now - last_emit_ts) < 0.8 and abs(float(pct) - float(last_pct)) < 1.0:
                return
        last_emit_ts = now
        last_pct = float(pct)
        push_event("copy", "syncing", path, size=total, message=f"{pct:.1f}%")

    return _on_chunk


def _run_one(a: dict[str, Any], *, client, strategy: Strategy, push_event: Callable) -> dict[str, Any]:
    kind = str(a.get("kind") or "")
    if kind == "copy":
        src: Endpoint = a["src"]
        dst: Endpoint = a["dst"]
        src_rel = str(a.get("src_rel") or "")
        dst_rel = str(a.get("dst_rel") or "")
        path = display_path(dst, dst_rel)
        size = a.get("_size")
        try:
            on_chunk = _chunk_reporter(path, size, push_event)
            st = copy_between(
                client,
                src,
                dst,
                src_rel,
                dst_rel,
                strategy=strategy,
                dst_exists=bool(a.get("dst_exists")) if a.get("dst_exists") is not None else None,
                expected_size=size,
                on_chunk=on_chunk,
            )
            return {"action": "copy", "status": st, "path": path, "size": size, "message": None}
        except Exception as e:
            msg = str(e).strip() or type(e).__name__
            return {"action": "copy", "status": "failed", "path": path, "size": size, "message": msg}

    if kind == "delete":
        dst: Endpoint = a["dst"]
        dst_rel = str(a.get("dst_rel") or "")
        path = display_path(dst, dst_rel)
        try:
            st = delete_at(client, dst, dst_rel)
            return {"action": "delete", "status": st, "path": path, "size": None, "message": None}
        except Exception as e:
            msg = str(e).strip() or type(e).__name__
            return {"action": "delete", "status": "failed", "path": path, "size": None, "message": msg}

    return {"action": "unknown", "status": "skipped", "path": "", "size": None, "message": None}


def _worker_count(actions: list[dict[str, Any]], strategy: Strategy) -> int:
    for action in actions:
        for endpoint in (action.get("src"), action.get("dst")):
            if isinstance(endpoint, Endpoint) and endpoint.type == "openlist":
                return 1
    return int(getattr(strategy, "concurrency", 1) or 1)


def _mark_syncing(actions: list[dict[str, Any]], progress: SyncProgress) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for a in actions:
        kind = str(a.get("kind") or "")
        if kind == "copy":
            src: Endpoint = a["src"]
            dst: Endpoint = a["dst"]
            src_rel = str(a.get("src_rel") or "")
            dst_rel = str(a.get("dst_rel") or "")
            size = a.get("_size")
            if size is None and src.type == "local":
                try:
                    root = sync_root_path()
                    base = _resolve_local_path(root, src.path)
                    p = _resolve_local_path(base, src_rel)
                    if p.exists() and p.is_file():
                        size = int(p.stat().st_size)
                except Exception:
                    size = None
            a2 = dict(a)
            a2["_size"] = size
            progress.push_event("copy", "syncing", display_path(dst, dst_rel), size=size)
            progress.persist(True)
            normalized.append(a2)
        elif kind == "delete":
            dst: Endpoint = a["dst"]
            dst_rel = str(a.get("dst_rel") or "")
            progress.push_event("delete", "syncing", display_path(dst, dst_rel))
            progress.persist(True)
            normalized.append(a)
        else:
            normalized.append(a)
    return normalized


def apply_local_actions(
    actions: list[dict[str, Any]], *, client, strategy: Strategy, progress: SyncProgress,
    cancel_checker: _CancelChecker | None,
) -> None:
    if cancel_checker is not None:
        cancel_checker.raise_if_cancelled()
    workers = _worker_count(actions, strategy)
    normalized = _mark_syncing(actions, progress)
    run_one = partial(_run_one, client=client, strategy=strategy, push_event=progress.push_event)
    cancelled = False
    with ThreadPoolExecutor(max_workers=workers) as ex:
        it = iter(normalized)
        inflight: set[Any] = set()

        def submit_next() -> bool:
            nonlocal cancelled
            if cancelled:
                return False
            try:
                a = next(it)
            except StopIteration:
                return False
            if cancel_checker is not None and cancel_checker.is_cancelled(force=a['kind'] == 'delete'):
                cancelled = True
                return False
            inflight.add(ex.submit(run_one, a))
            return True

        for _ in range(max(0, int(workers))):
            if not submit_next():
                break

        while inflight:
            done, pending = wait(inflight, return_when=FIRST_COMPLETED)
            inflight = pending
            for fut in done:
                r = fut.result()
                progress.push_event(
                    r.get("action") or "",
                    r.get("status") or "",
                    r.get("path") or "",
                    size=r.get("size"),
                    message=r.get("message"),
                )
            while len(inflight) < int(workers):
                if not submit_next():
                    break

        if cancel_checker is not None and cancel_checker.is_cancelled():
            cancelled = True

    if cancelled:
        progress.persist(True)
        raise SyncCancelled(cancel_checker.message if cancel_checker is not None else "cancelled")
