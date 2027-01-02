from __future__ import annotations

import posixpath
import time
from functools import partial
from typing import Any, Callable, Literal

from app.extensions.runtime.execution_log import ExecutionLog

from .endpoints import Endpoint, Strategy, _join_openlist
from .lifecycle import SyncCancelled, _CancelChecker, _now_ts
from .progress import SyncProgress
from .transfer import ensure_openlist_abs_dir


def get_openlist_task_outcome(data: dict[str, Any]) -> Literal["success", "failed", "pending", "unknown"]:
    state = str(data.get("state", data.get("State"))).strip().lower()
    # OpenList's tache states distinguish canceled/failed from canceling/retrying.
    if state in {"2", "success", "succeeded"}:
        return "success"
    if state in {"4", "7", "canceled", "cancelled", "failed", "error"}:
        return "failed"
    if state in {
        "0", "1", "3", "5", "6", "8", "9", "pending", "running", "canceling", "cancelling",
        "errored", "failing", "waitingretry", "waiting_retry", "beforeretry", "before_retry",
    }:
        return "pending"
    return "unknown"


def copy_task_name(task):
    name = str(task.get('name') or '')
    if name.startswith('copy ['):
        refs = name.split(') to [')
        name = refs[0].partition('](')[2] if len(refs) == 2 else ''
    return posixpath.basename(name)


def missing_copy_task(exc):
    return (str(getattr(exc, 'api_code', '')) == '404'
            and 'task not found' in str(getattr(exc, 'api_message', '')).lower())


def copy_task_lists(client, ids):
    # Only a valid pair of listings can establish that a receipt has disappeared.
    found = {}
    for fetch in (client.task_undone, client.task_done):
        response = fetch('copy')
        rows = response.get('data')
        if isinstance(rows, dict):
            rows = next((rows[k] for k in ('tasks', 'items', 'content') if k in rows), None)
        if str(response.get('code')) != '200' or not isinstance(rows, list):
            raise RuntimeError('无法核实 AList 复制队列')
        for row in rows:
            if not isinstance(row, dict) or not row.get('id'):
                raise RuntimeError('AList 复制队列条目不完整')
            tid = str(row['id'])
            if tid in ids:
                found.setdefault(tid, row)
    return found


def _group_actions(actions: list[dict[str, Any]]):
    copy_groups: dict[str, dict[str, Any]] = {}
    delete_groups: dict[str, list[str]] = {}

    for a in actions:
        kind = a.get("kind")
        if kind == "copy":
            src: Endpoint = a["src"]
            dst: Endpoint = a["dst"]
            src_rel = str(a.get("src_rel") or "")
            dst_rel = str(a.get("dst_rel") or "")
            src_abs = _join_openlist(src.path, src_rel)
            dst_abs = _join_openlist(dst.path, dst_rel)
            src_dir = posixpath.dirname(src_abs) or "/"
            name = posixpath.basename(src_abs)
            dst_dir = posixpath.dirname(dst_abs) or "/"
            key = f"{src_dir} -> {dst_dir}"
            group = copy_groups.get(key)
            if group is None:
                group = {"src_dir": src_dir, "dst_dir": dst_dir, "names": []}
                copy_groups[key] = group
            group["names"].append(name)
        elif kind == "delete":
            dst: Endpoint = a["dst"]
            dst_rel = str(a.get("dst_rel") or "")
            dst_abs = _join_openlist(dst.path, dst_rel)
            dst_dir = posixpath.dirname(dst_abs) or "/"
            name = posixpath.basename(dst_abs)
            delete_groups.setdefault(dst_dir, []).append(name)
    return copy_groups, delete_groups


def _map_tasks(tasks: list, batch_paths: list[str]) -> tuple[dict[str, str], set[str], str | None]:
    tid_to_path: dict[str, str] = {}
    task_ids: set[str] = set()
    name_to_path = {posixpath.basename(p): p for p in batch_paths}
    mapped_paths: set[str] = set()
    mapping_error = None
    for t in tasks:
        if not isinstance(t, dict):
            mapping_error = "invalid OpenList copy task"
            continue
        tid = str(t.get("id") or "").strip()
        task_name = str(t.get('name') or '')
        path = name_to_path.get(task_name) or name_to_path.get(copy_task_name(t))
        if not tid or not path or tid in task_ids or path in mapped_paths:
            mapping_error = f"cannot uniquely map OpenList copy task {tid!r} to a requested file"
        else:
            tid_to_path[tid] = path
            mapped_paths.add(path)
        if tid:
            task_ids.add(tid)
    return tid_to_path, task_ids, mapping_error


def _copy_receipts(resp: dict[str, Any]) -> list | None:
    data = resp.get("data")
    if data is not None and not isinstance(data, dict):
        raise RuntimeError("invalid OpenList copy response data")
    tasks = data.get("tasks") if data is not None else None
    if tasks is not None and not isinstance(tasks, list):
        raise RuntimeError("invalid OpenList copy task list")
    if not tasks:
        if str(resp.get("code")) != "200":
            raise RuntimeError("OpenList did not confirm immediate copy completion")
    return tasks


def apply_server_actions(
    actions: list[dict[str, Any]],
    *,
    client,
    strategy: Strategy,
    progress: SyncProgress,
    cancel_checker: _CancelChecker | None,
    verify_received: Callable,
    on_copy_tasks: Callable[[Any, list[dict[str, Any]]], None] | None = None,
    manifest: dict | None = None,
) -> None:
    log = progress.log
    push_event = progress.push_event
    flush_now = partial(progress.persist, True)
    copy_groups, delete_groups = _group_actions(actions)
    for group in copy_groups.values():
        names: list[str] = list(group["names"])
        for i in range(0, len(names), strategy.openlist_copy_batch_size):
            if cancel_checker is not None:
                cancel_checker.raise_if_cancelled()
            batch = names[i : i + strategy.openlist_copy_batch_size]
            batch_paths = [posixpath.normpath(posixpath.join(group["dst_dir"], str(name))) for name in batch]
            if strategy.request_interval_seconds > 0:
                time.sleep(strategy.request_interval_seconds)
            ensure_openlist_abs_dir(client, str(group["dst_dir"]), log=log)
            for p in batch_paths:
                push_event("copy", "syncing", p)
            flush_now()
            if cancel_checker is not None:
                cancel_checker.raise_if_cancelled(force=True)
            done_paths: set[str] = set()
            calling_observer = False
            try:
                log.line(f"openlist fs_copy: src_dir={group['src_dir']} dst_dir={group['dst_dir']} count={len(batch)}")
                resp = client.fs_copy(
                    group["src_dir"],
                    group["dst_dir"],
                    batch,
                    overwrite=strategy.overwrite,
                    skip_existing=not strategy.overwrite,
                    merge=False,
                )
                tasks = _copy_receipts(resp)
                if not tasks:
                    for p in batch_paths:
                        push_event("copy", "success", p)
                        done_paths.add(p)
                    continue

                if on_copy_tasks is not None:
                    calling_observer = True
                    on_copy_tasks(client, [dict(t) for t in tasks if isinstance(t, dict)])
                    calling_observer = False
                tid_to_path, task_ids, mapping_error = _map_tasks(tasks, batch_paths)

                def _emit_terminal(tid: str, status: str, message: str | None) -> None:
                    if not mapping_error:
                        path = tid_to_path[tid]
                        push_event("copy", status, path, message=message)
                        done_paths.add(path)
                        if manifest is None:
                            flush_now()

                def _verify_missing(ids):
                    names = {tid: posixpath.basename(tid_to_path[tid]) for tid in ids}
                    verify_received(Endpoint('openlist', group['dst_dir']), names.values(), manifest, strategy)
                    for tid in ids:
                        _emit_terminal(tid, 'skipped', 'AList 回执已丢失，目标文件已核验，保留源文件')

                def _emit_progress(tid: str, progress: float) -> None:
                    path = tid_to_path.get(tid)
                    if path and not mapping_error:
                        push_event("copy", "syncing", path, message=f"{progress:.1f}%")

                _wait_openlist_tasks(
                    client,
                    "copy",
                    task_ids,
                    log=log,
                    flush_now=flush_now,
                    on_item_progress=_emit_progress,
                    on_terminal=_emit_terminal,
                    cancel_checker=cancel_checker,
                    on_missing=_verify_missing if manifest is not None and not mapping_error else None,
                )
                if mapping_error:
                    raise RuntimeError(mapping_error)
                for p in batch_paths:
                    if p not in done_paths:
                        push_event("copy", "failed", p, message="OpenList did not confirm a copy task for this file")
            except SyncCancelled:
                raise
            except Exception as e:
                log.line(
                    "openlist fs_copy failed: "
                    f"src_dir={group.get('src_dir')} dst_dir={group.get('dst_dir')} "
                    f"batch={batch[:10]}{'...' if len(batch) > 10 else ''} "
                    f"err={str(e).strip() or type(e).__name__} "
                    f"http_status={getattr(e, 'http_status', None)} api_code={getattr(e, 'api_code', None)} api_message={getattr(e, 'api_message', None)}"
                )
                for p in batch_paths:
                    if p not in done_paths:
                        push_event("copy", "failed", p, message=str(e).strip() or type(e).__name__)
                if calling_observer or manifest is not None:
                    flush_now()
                    raise

    for dst_dir, names in delete_groups.items():
        for i in range(0, len(names), 200):
            if cancel_checker is not None:
                cancel_checker.raise_if_cancelled()
            batch = names[i : i + 200]
            try:
                if strategy.request_interval_seconds > 0:
                    time.sleep(strategy.request_interval_seconds)
                for name in batch:
                    push_event("delete", "syncing", posixpath.normpath(posixpath.join(dst_dir, str(name))))
                flush_now()
                if cancel_checker is not None:
                    cancel_checker.raise_if_cancelled(force=True)
                response = client.fs_remove(dst_dir, batch, allow_retry=False)
                if str(response.get('code')) != '200':
                    raise RuntimeError('未确认目标文件删除成功')
                for name in batch:
                    push_event("delete", "success", posixpath.normpath(posixpath.join(dst_dir, str(name))))
            except SyncCancelled:
                raise
            except Exception as e:
                for name in batch:
                    push_event("delete", "failed", posixpath.normpath(posixpath.join(dst_dir, str(name))), message=str(e))


def _wait_openlist_tasks(
    client,
    task_type: str,
    task_ids: set[str],
    *,
    log: ExecutionLog,
    on_terminal: Callable[[str, str, str | None], None],
    flush_now: Callable[[], None] | None = None,
    on_item_progress: Callable[[str, float], None] | None = None,
    cancel_checker: _CancelChecker | None,
    on_missing: Callable[[set[str]], None] | None = None,
) -> None:
    pending = set(task_ids)
    last_print = 0.0
    start_ts = _now_ts()
    fail_counts: dict[str, int] = {}
    progress_last_emit: dict[str, float] = {}
    progress_last_val: dict[str, float] = {}

    def finish(tid: str, data: dict[str, Any]) -> None:
        outcome = get_openlist_task_outcome(data)
        state = data.get("state", data.get("State"))
        if outcome == "success":
            on_terminal(tid, "success", None)
        elif outcome == "failed":
            err = str(data.get("error", data.get("Error")) or "").strip()
            on_terminal(tid, "failed", err or f"OpenList task {tid} did not succeed (state={state!r})")
        else:
            on_terminal(tid, "failed", f"OpenList task {tid} has no confirmed final state (state={state!r})")
        pending.remove(tid)

    while pending:
        if cancel_checker is not None and cancel_checker.is_cancelled():
            try:
                client.task_cancel_some(task_type, list(pending))
            except Exception:
                pass
            if flush_now is not None:
                flush_now()
            raise SyncCancelled(cancel_checker.message or "cancelled")
        missing = set()
        for tid in list(pending):
            info_error = None
            try:
                info = client.task_info(task_type, tid)
                data = info.get("data")
            except Exception as e:
                data = None
                info_error = e
            if not isinstance(data, dict) or ("id" in data and str(data["id"]).strip() != tid):
                data = {}
            outcome = get_openlist_task_outcome(data)
            if outcome == "unknown":
                fail_counts[tid] = fail_counts.get(tid, 0) + 1
                if fail_counts[tid] >= 3:
                    if on_missing and missing_copy_task(info_error):
                        missing.add(tid)
                        continue
                    try:
                        items = client.task_done(task_type).get("data")
                    except Exception:
                        items = None
                    if isinstance(items, dict):
                        items = items.get("tasks") or items.get("items") or items.get("content")
                    matches = [it for it in items if isinstance(it, dict) and str(it.get("id") or "").strip() == tid] if isinstance(items, list) else []
                    if matches:
                        log.line(f"openlist task {tid}: found in done list")
                        finish(tid, matches[0] if len(matches) == 1 else {})
                        continue
                    if info_error is None:
                        finish(tid, data)
                        continue
                if info_error is not None and _now_ts() - last_print > 2:
                    log.line(
                        f"openlist task {tid}: info failed err={str(info_error).strip() or type(info_error).__name__} "
                        f"http_status={getattr(info_error, 'http_status', None)} api_code={getattr(info_error, 'api_code', None)} "
                        f"api_message={getattr(info_error, 'api_message', None)}"
                    )
                    if flush_now is not None:
                        flush_now()
                continue

            fail_counts[tid] = 0
            progress = data.get("progress")
            if on_item_progress is not None and progress is not None:
                try:
                    pv = float(progress)
                except (TypeError, ValueError):
                    pv = None
                now_ts = _now_ts()
                since_last = now_ts - progress_last_emit.get(tid, 0.0)
                last_val = progress_last_val.get(tid)
                if pv is not None and since_last >= 2.0 and (last_val is None or abs(pv - last_val) >= 0.5 or since_last >= 6.0):
                    on_item_progress(tid, pv)
                    progress_last_emit[tid] = now_ts
                    progress_last_val[tid] = pv
            if outcome in {"success", "failed"}:
                finish(tid, data)
            if _now_ts() - last_print > 2:
                log.line(f"openlist task {tid}: state={data.get('state', data.get('State'))} progress={progress}")
                if flush_now is not None:
                    flush_now()
        if missing:
            listed = copy_task_lists(client, missing)
            for tid, row in listed.items():
                if get_openlist_task_outcome(row) in ('success', 'failed'):
                    finish(tid, row)
            missing.difference_update(listed)
            if missing:
                on_missing(missing)
                pending.difference_update(missing)
        if not pending:
            break
        if _now_ts() - start_ts > 6 * 3600:
            raise RuntimeError(f"openlist tasks timeout: {sorted(pending)[:5]}{'...' if len(pending) > 5 else ''}")
        if _now_ts() - last_print > 2:
            last_print = _now_ts()
        time.sleep(1.0)
