from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import bad_request
from app.extensions.runtime.execution_log import ExecutionLog
from app.models.sync_execution import SyncExecution
from app.models.sync_task import SyncTask
from app.models.sync_task_drama_link import SyncTaskDramaLink
from app.services.aggregate.plan import aggregate_roles
from app.services.notifications.sync_notify import send_sync_execution_notification
from app.services.openlist.settings import get_openlist_client
from app.services.sync.recovery import active_sync_runs
from app.services.sync.source_cleanup import CleanupQueue
from app.services.sync.paths import sync_root_path, validate_sync_deletions

from .cleanup import SourceCleanup
from .endpoints import Endpoint, FileMeta, Strategy, SyncSpec, _join_openlist, _norm_rel, _resolve_local_path, display_path
from .lifecycle import SyncCancelled, SyncRun, _CancelChecker, initial_stats
from .local import apply_local_actions
from .openlist import apply_server_actions
from .plan import build_actions, initial_file_rows, split_actions
from .plugins import run_plugins
from .progress import SyncProgress, store_file_rows
from .scan import cleanup_metadata, load_baseline, persist_snapshots, scan_local, scan_openlist
from .transfer import ensure_openlist_abs_dir


def _validate_request(db: Session, task: SyncTask, aggregate_batch: dict | None, drama_uids: list[str] | None) -> dict | None:
    if not bool(getattr(task, "enabled", True)):
        raise bad_request("SYNC_TASK_DISABLED", "同步任务已禁用")

    manifest = None
    if aggregate_batch is not None:
        if aggregate_batch.get('stage') != 'library':
            manifest = aggregate_batch.get('files')
            if (aggregate_batch.get('stage') not in ('download', 'upload') or not isinstance(manifest, dict)
                    or not manifest or any(not isinstance(n, str) or not n or n != _norm_rel(n)
                                           or '/' in n or n == '..' for n in manifest)):
                raise bad_request('AGGREGATE_MANIFEST', '本批转存清单为空或无效，请重置进度后重新执行追剧')
            if task.mode != 'one_way':
                raise bad_request('AGGREGATE_MODE', '聚合下载和上传只支持单向同步')
    elif not drama_uids:
        # Standalone entry points must not run a private stage as a full-directory sync.
        roles = aggregate_roles(db).get(task.uid)
        if roles and (any(r['managed'] for r in roles) or not db.scalar(select(SyncTaskDramaLink.task_uid)
                .where(SyncTaskDramaLink.sync_task_uid == task.uid).limit(1))):
            raise bad_request('AGGREGATE_OWNED', '请从聚合追剧发起，不能单独执行内部阶段')
    return manifest


class SyncExecutor:
    def __init__(self, db: Session):
        self.db = db
        self._openlist_client = None

    def openlist_client(self):
        if self._openlist_client is None:
            self._openlist_client = get_openlist_client(self.db)
        return self._openlist_client

    def run_sync_task(
        self,
        task: SyncTask,
        *,
        log: ExecutionLog | None = None,
        strategy_override: dict[str, Any] | None = None,
        drama_uids: list[str] | None = None,
        aggregate_batch: dict | None = None,
        notify_failure: bool = True,
        on_started: Callable[[SyncExecution], None] | None = None,
        on_copy_tasks: Callable[[Any, list[dict[str, Any]]], None] | None = None,
    ) -> SyncExecution:
        manifest = _validate_request(self.db, task, aggregate_batch, drama_uids)
        if manifest is not None:
            strategy_override = {**(strategy_override or {}), 'one_way_delete_extras': False}
        log = log or ExecutionLog()
        log.set_stage("start")
        log.section("同步开始")
        log.line(f"执行时间: {log.started_at.strftime('%Y-%m-%d %H:%M:%S')}")
        log.line(f"任务名称: {str(getattr(task, 'name', '') or '')}")
        log.line("")

        source = Endpoint(type=str(task.source_type or "").strip(), path=str(task.source_path or "").strip())
        target = Endpoint(type=str(task.target_type or "").strip(), path=str(task.target_path or "").strip())
        mode = str(getattr(task, "mode", "") or "one_way").strip() or "one_way"
        strategy = self.load_strategy(task, override=strategy_override)
        validate_sync_deletions(task, delete_source=strategy.delete_source_after_success,
                                delete_extras=strategy.one_way_delete_extras)
        client = self.openlist_client() if "openlist" in (source.type, target.type) else None
        spec = SyncSpec(source, target, mode, strategy, manifest)
        queue = None
        if strategy.delete_source_after_success:
            queue = CleanupQueue(task.uid, source, target, drama_uids)

        run = SyncRun.start(self.db, task, log)
        execution = run.execution
        cancel_checker = _CancelChecker(run.execution_id)
        active_sync_runs.add(run.execution_id)
        try:
            if on_started is not None:
                on_started(execution)
            cancel_checker.raise_if_cancelled()
            source_map, target_map = self._scan_pair(spec, client, log, cancel_checker)
            cleanup = SourceCleanup(queue, spec, source_map, target_map, client, log) if queue else None
            recovered = cleanup.recover(cancel_checker) if cleanup else 0

            log.set_stage("diff")
            log.section("生成差异")
            task_id = int(task.id)
            baseline = load_baseline(self.db, task_id) if mode == "two_way" else None
            stamp = datetime.now().strftime("%Y%m%d%H%M%S") if baseline is not None else ""
            actions = build_actions(spec, source_map, target_map, baseline=baseline, conflict_stamp=stamp)
            log.line(f"动作数: {len(actions)}")

            log.set_stage("apply")
            log.section("执行同步")
            file_rows = initial_file_rows(spec, actions, source_map, target_map)
            skipped = sum(v["status"] == "skipped" for v in file_rows.values())
            stats = initial_stats(len(file_rows), skipped, recovered)
            store_file_rows(self.db, execution, file_rows)
            del file_rows
            if cleanup:
                cleanup.track(actions)
            progress = SyncProgress(run.execution_id, log, stats, flush_terminal=manifest is not None,
                                    on_copy_success=cleanup.record if cleanup else None)
            self._apply_actions(actions, spec, client, progress, cancel_checker, cleanup, on_copy_tasks)

            failed_files = int(stats.get("failed_files") or 0)
            if failed_files:
                log.set_stage("error")
                log.section("同步失败")
                log.line(f"{failed_files} 个文件同步失败")
            elif mode == "two_way":
                log.set_stage("rescan")
                log.section("刷新快照")
                cancel_checker.raise_if_cancelled()
                source_map = self.scan_endpoint(source, strategy=strategy, cancel_checker=cancel_checker)
                target_map = self.scan_endpoint(target, strategy=strategy, cancel_checker=cancel_checker)

            if not failed_files and manifest is None:
                persist_snapshots(self.db, task_id, spec, source_map, target_map)
            run_plugins(self.db, task, spec, execution, stats, log)
            run.finish(log, stats, failed_files, cleanup.errors if cleanup else {})
            if failed_files and notify_failure:
                send_sync_execution_notification(self.db, task, execution)
            if not failed_files:
                log.section("同步完成")
            return execution
        except Exception as exc:
            if run.interrupt(log, exc):
                return execution
            if notify_failure:
                send_sync_execution_notification(self.db, task, execution)
            raise
        finally:
            active_sync_runs.discard(run.execution_id)
            run.release_if_needed()

    def _apply_actions(
        self, actions: list[dict[str, Any]], spec: SyncSpec, client, progress: SyncProgress,
        cancel_checker: _CancelChecker, cleanup: SourceCleanup | None,
        on_copy_tasks: Callable[[Any, list[dict[str, Any]]], None] | None,
    ) -> None:
        # A short scan can finish inside the polling interval after the first stop request.
        cancel_checker.raise_if_cancelled(force=True)
        progress.persist(True)
        progress.emit_progress()

        def apply_batch(batch):
            server_actions, local_actions = split_actions(batch)
            if server_actions:
                apply_server_actions(
                    server_actions, client=client, strategy=spec.strategy, progress=progress,
                    cancel_checker=cancel_checker, verify_received=self.verify_received,
                    on_copy_tasks=on_copy_tasks, manifest=spec.manifest,
                )
            if local_actions:
                apply_local_actions(
                    local_actions, client=client, strategy=spec.strategy, progress=progress, cancel_checker=cancel_checker,
                )

        stopped = None
        try:
            # Mirroring may copy locally and delete remotely. Finish all copies before either kind of delete.
            deletes = [a for a in actions if a['kind'] == 'delete']
            copies = [a for a in actions if a['kind'] == 'copy'] if deletes else actions
            apply_batch(copies)
            if deletes:
                cancel_checker.raise_if_cancelled(force=True)
                if progress.stats['failed_files'] or progress.stats['copied_files'] < len(copies):
                    for action in deletes:
                        progress.push_event('delete', 'skipped', display_path(action['dst'], action['dst_rel']),
                                            message='本次复制未全部成功，保留目标文件')
                else:
                    apply_batch(deletes)
            if actions:
                progress.persist(True)
        except SyncCancelled as exc:
            # Stop new copies, but finish the authorized cleanup for acknowledged files.
            stopped = exc
        if cleanup:
            cleanup.finish(progress)
        progress.drain()
        if stopped:
            progress.persist(True)
            raise stopped
        if cleanup and cancel_checker.is_cancelled(force=True):
            progress.persist(True)
            raise SyncCancelled(cancel_checker.message or 'cancelled')

    def _scan_pair(
        self, spec: SyncSpec, client, log: ExecutionLog, cancel_checker: _CancelChecker,
    ) -> tuple[dict[str, FileMeta], dict[str, FileMeta]]:
        source, target, mode = spec.source, spec.target, spec.mode
        strategy, manifest = spec.strategy, spec.manifest
        log.set_stage("scan")
        log.section("扫描文件")
        directories = [(target, "目标")]
        if mode == "two_way":
            directories.append((source, "源"))
        for endpoint, label in directories:
            if endpoint.type != "openlist":
                continue
            try:
                log.line(f"确保{label}目录存在: {_join_openlist(endpoint.path, '')}")
                ensure_openlist_abs_dir(client, endpoint.path, log=log)
            except Exception as e:
                log.line(f"{label}目录创建失败: type=openlist path={endpoint.path} err={str(e).strip() or type(e).__name__}")

        try:
            log.line(f"扫描源端: type={source.type} path={source.path}")
            source_map = self.scan_endpoint(
                source, strategy=strategy, cancel_checker=cancel_checker, manifest=manifest,
                require_complete=mode == 'one_way' and strategy.one_way_delete_extras,
            )
        except Exception as e:
            log.line(f"扫描源端失败: type={source.type} path={source.path} err={str(e).strip() or type(e).__name__}")
            raise
        try:
            log.line(f"扫描目标端: type={target.type} path={target.path}")
            target_map = self.scan_endpoint(target, strategy=strategy, cancel_checker=cancel_checker, manifest=manifest)
        except Exception as e:
            log.line(f"扫描目标端失败: type={target.type} path={target.path} err={str(e).strip() or type(e).__name__}")
            raise

        if manifest is not None:
            log.line(f'本批转存清单：{len(manifest)} 个文件，仅处理清单内文件')
            for rel in manifest:
                if rel in target_map and target_map[rel].is_dir:
                    raise RuntimeError(f'目标存在同名目录，已停止本批传输：{rel}')
            source_map = {rel: meta for rel, meta in source_map.items()
                          if rel in manifest and not meta.is_dir and (not manifest[rel] or meta.size == manifest[rel])}
        log.line(f"源: {len(source_map)} 项")
        log.line(f"目标: {len(target_map)} 项")
        return source_map, target_map

    def load_strategy(self, task: SyncTask, *, override: dict[str, Any] | None) -> Strategy:
        base: dict[str, Any] = {}
        raw = getattr(task, "strategy_json", None)
        if raw:
            try:
                base = json.loads(raw)
            except Exception:
                base = {}
        if override:
            base = {**base, **override}

        def _b(name: str, default: bool) -> bool:
            return bool(base.get(name, default))

        def _i(name: str, default: int, lo: int, hi: int) -> int:
            v = base.get(name, default)
            try:
                v = int(v)
            except Exception:
                v = default
            return max(lo, min(hi, v))

        def _f(name: str, default: float, lo: float, hi: float) -> float:
            v = base.get(name, default)
            try:
                v = float(v)
            except Exception:
                v = default
            return max(lo, min(hi, v))

        return Strategy(
            overwrite=_b("overwrite", False),
            one_way_delete_extras=_b("one_way_delete_extras", False),
            delete_source_after_success=base.get('delete_source_after_success') is True,
            force_refresh=_b("force_refresh", False) or base.get('delete_source_after_success') is True,
            concurrency=_i("concurrency", 4, 1, 32),
            request_interval_seconds=_f("request_interval_seconds", 0.0, 0.0, 5.0),
            openlist_copy_batch_size=_i("openlist_copy_batch_size", 200, 1, 5000),
        )

    def scan_endpoint(self, endpoint: Endpoint, *, strategy: Strategy, cancel_checker: _CancelChecker | None = None,
                       manifest: dict | None = None, require_complete: bool = False) -> dict[str, FileMeta]:
        if cancel_checker is not None:
            cancel_checker.raise_if_cancelled()
        if endpoint.type == "openlist":
            client = self.openlist_client()
            return scan_openlist(
                client,
                endpoint.path,
                refresh=strategy.force_refresh or require_complete,
                interval=strategy.request_interval_seconds,
                cancel_checker=cancel_checker,
                manifest=manifest,
                require_complete=require_complete,
            )
        if endpoint.type == "local":
            root = sync_root_path()
            root.mkdir(parents=True, exist_ok=True)
            base = _resolve_local_path(root, endpoint.path)
            return scan_local(base, cancel_checker=cancel_checker, manifest=manifest, require_complete=require_complete)
        raise bad_request("SYNC_ENDPOINT_INVALID", "无效的同步端点类型")

    def verify_received(self, target, names, manifest, strategy):
        names = set(names)
        if not names or any(not manifest.get(name) or int(manifest[name]) <= 0 for name in names):
            raise RuntimeError('无法确认回执缺失文件的名称或大小')
        client = self.openlist_client() if target.type == 'openlist' else None
        actual = cleanup_metadata(client, target, '', list(names), strategy)
        if any(n not in actual or actual[n].is_dir or actual[n].size != manifest[n] for n in names):
            raise RuntimeError('AList 回执已丢失，目标文件缺失或大小不符，已停止后续批次')
