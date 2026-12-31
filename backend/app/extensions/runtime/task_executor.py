from __future__ import annotations

import json
import logging
import traceback
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from threading import Lock
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import event, select
from sqlalchemy.orm import Session
from treelib import Tree

from app.core.errors import bad_request
from app.db.session import SessionLocal
from app.extensions.runtime.account_manager import DatabaseAccountManager
from app.extensions.runtime.drama_executor import DramaTaskExecutor, SkipTask
from app.extensions.runtime.execution_log import ExecutionLog
from app.extensions.runtime.plugin_hooks import PluginHookRunner
from app.extensions.runtime.plugin_loader import sync_plugin_definitions
from app.extensions.runtime.plugin_registry import PluginRegistry
from app.models.task import Task
from app.models.task_execution import TaskExecution
from app.services.drama_share_autoupdate import auto_update_enabled
from app.services.drama_filters import ShareDirectoryCache
from app.services.drama_update_progress import AiredProgress, load_aired_progress


logger = logging.getLogger(__name__)

# Ordinary drama runs only persist their execution record after the transfer.
_activity_lock = Lock()
_active_runs = Counter()
_deleting = set()


def reserve_drama_deletion(db: Session, uid: str) -> None:
    deletion = db.get_transaction()
    with _activity_lock:
        if _active_runs[uid] or uid in _deleting:
            raise bad_request('TASK_BUSY', '追剧任务正在执行或删除，请稍后重试')
        _deleting.add(uid)

    @event.listens_for(db, 'after_transaction_end')
    def release(session, transaction):
        if transaction is deletion:
            with _activity_lock:
                _deleting.discard(uid)


def _truncate(s: str, max_len: int) -> str:
    s = str(s or "")
    if max_len <= 0:
        return ""
    if len(s) <= max_len:
        return s
    return f"{s[:max_len]}...(truncated,len={len(s)})"


@dataclass(slots=True)
class ExecutionPayload:
    status: str
    message: str | None
    tree_summary: str | None
    stage: str | None
    run_log: str | None
    adapter_snapshot: dict[str, Any]
    plugins_snapshot: list[dict[str, Any]]


def update_file_min_date(db, task, snapshot_row, emit_line, progress, source_day: str | None) -> str | None:
    # None means the latest saved episode was not part of this transfer.
    if source_day is None or not snapshot_row or not progress or not progress.episode:
        return
    if task.tmdb_media_type != 'tv' or task.tmdb_id != progress.tmdb_id:
        return
    try:
        addition = json.loads(task.addition_json or '{}')
        if str(addition.get('auto_update_file_min_date') or '').strip() != '1':
            return
        if not progress.reached(snapshot_row.saved_latest_season, snapshot_row.saved_latest_episode):
            return
        if not source_day:
            episode = f'S{snapshot_row.saved_latest_season:02d}E{snapshot_row.saved_latest_episode:02d}'
            warning = f'⚠️《{task.taskname}》{episode} 分享源文件修改时间缺失或无效，未更新文件时间过滤。'
            emit_line(warning)
            return warning
        old_date = str(addition.get('file_min_date') or '').strip()
        if source_day != old_date:
            addition['file_min_date'] = source_day
            task.addition_json = json.dumps(addition, ensure_ascii=False)
            db.commit()
            emit_line(f"自动更新文件时间过滤: {old_date or '(无)'} -> {source_day}（分享源文件）")
    except Exception:
        pass


class TaskExecutor:
    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _task_to_dict(task: Task) -> dict[str, Any]:
        return {
            'task_uid': task.task_uid,
            'task_type': task.task_type,
            'taskname': task.taskname,
            'shareurl': task.shareurl,
            'savepath': task.savepath,
            'pattern': task.pattern or '',
            'replace': task.replace or '',
            'ignore_extension': task.ignore_extension,
            'account_name': task.account_name,
            'tmdb_id': task.tmdb_id,
            'tmdb_media_type': task.tmdb_media_type,
            'enabled': task.enabled,
            'addition': json.loads(task.addition_json) if task.addition_json else {},
            'extra': json.loads(task.extra_json) if task.extra_json else {},
        }

    def _execute_with_adapter(self, adapter: Any, task_data: dict[str, Any]) -> Tree:
        pwd_id, passcode, pdir_fid, _ = adapter.extract_url(task_data['shareurl'])
        token_response = adapter.get_stoken(pwd_id, passcode)
        if token_response.get('status') != 200:
            raise RuntimeError(token_response.get('message') or '获取分享 token 失败')
        stoken = token_response['data']['stoken']
        detail = adapter.get_detail(pwd_id, stoken, pdir_fid or '')
        items = (((detail or {}).get('data') or {}).get('list')) or []

        tree = Tree()
        tree.create_node(task_data['taskname'], 'root')
        if not items:
            tree.create_node('无可处理文件', 'empty', parent='root')
            return tree

        for index, item in enumerate(items[:200], start=1):
            node_id = f'node-{index}'
            name = item.get('file_name') or item.get('name') or item.get('fid') or f'item-{index}'
            tree.create_node(str(name), node_id, parent='root')
        return tree

    def _capture_snapshot(self, task, task_data, adapter, log):
        from app.services.task_savepath_snapshot import capture_and_upsert_snapshot

        try:
            row = capture_and_upsert_snapshot(
                self.db, task_uid=str(getattr(task, 'task_uid', '') or '').strip(),
                savepath=task_data.get('savepath'), adapter=adapter,
                account_name=str(getattr(adapter, 'account_name', '') or getattr(task, 'account_name', '') or '').strip(),
                emit_line=log.line,
            )
            if row is not None:
                self.db.commit()
                self.db.refresh(row)
            return row
        except Exception:
            return None

    def run_task(self, task: Task, **options) -> TaskExecution:
        for execution in self.iter_runs(task, **options):
            pass
        # Direct callers do not use the manual/scheduled notification collectors.
        warnings = (getattr(execution, '_suspect_folders', None) or getattr(execution, '_tv_skips', None)
                    or getattr(execution, '_source_time_warning', None))
        if warnings and not getattr(task, '_aggregate_batch', None):
            from app.services.notifications.sender import send_runtime
            from app.services.notifications.task_notify import DRAMA_NOTIFY_TITLE, build_task_section

            try:
                section, notify = build_task_section(task, execution)
                if notify:
                    send_runtime(self.db, DRAMA_NOTIFY_TITLE, section)
            except Exception:
                logger.warning('追剧资源提醒发送失败 task_id=%s', task.id, exc_info=True)
        return execution

    def iter_runs(self, task: Task, **options):
        if task.task_type != 'drama' or not options.get('persist_execution', True) or not task.id:
            yield from self._iter_runs(task, **options)
            return
        uid = task.task_uid
        with _activity_lock:
            if uid in _deleting:
                raise bad_request('TASK_BUSY', '追剧任务正在删除')
            _active_runs[uid] += 1
        try:
            if self.db.scalar(select(Task.task_uid).where(Task.id == task.id)) != uid:
                raise bad_request('TASK_CHANGED', '追剧任务已删除，请刷新后重试')
            yield from self._iter_runs(task, **options)
        finally:
            with _activity_lock:
                _active_runs[uid] -= 1
                if not _active_runs[uid]:
                    del _active_runs[uid]

    def _iter_runs(self, task: Task, *, log=None, persist_execution=True, account_manager=None,
                   init_account_for_task=True, defer_plugins=False, keep_runtime_tree=False, share_cache=None,
                   progress: AiredProgress | None = None):
        if not task.enabled:
            raise bad_request('TASK_DISABLED', '任务已禁用')
        log = log or ExecutionLog()
        drama = task.task_type == 'drama' and not getattr(task, '_aggregate_batch', None)
        extra = json.loads(task.extra_json or '{}') if drama else {}
        if drama:
            # A queued task can be rebound between the scheduler's snapshot and execution.
            tid = task.tmdb_id if task.tmdb_media_type == 'tv' else None
            if progress is None or progress.tmdb_id != tid:
                progress = load_aired_progress(self.db, task)
        if extra.get('aggregate'):
            if not persist_execution or not task.id:
                raise bad_request('AGGREGATE_SAVE_FIRST', '请先保存聚合任务再执行')
            from app.extensions.runtime.aggregate_drama import run_aggregate
            yield run_aggregate(self, task, log, account_manager, defer_plugins, keep_runtime_tree, progress)
            return

        yield self._run_once(task, log=log, persist_execution=persist_execution, account_manager=account_manager,
                             init_account_for_task=init_account_for_task, defer_plugins=defer_plugins,
                             keep_runtime_tree=keep_runtime_tree, share_cache=share_cache, progress=progress)

    def _run_once(
        self,
        task: Task,
        *,
        log: ExecutionLog | None = None,
        persist_execution: bool = True,
        account_manager: DatabaseAccountManager | None = None,
        init_account_for_task: bool = True,
        defer_plugins: bool = False,
        keep_runtime_tree: bool = False,
        share_cache: ShareDirectoryCache | None = None,
        progress: AiredProgress | None = None,
    ) -> TaskExecution:
        if not task.enabled:
            raise bad_request('TASK_DISABLED', '任务已禁用')

        log = log or ExecutionLog()
        batch = getattr(task, '_aggregate_batch', None)
        run_tree = None
        if task.task_type == 'drama':
            run_tree = batch.tree if batch else Tree()
            if not batch:
                run_tree.create_node(task.taskname, 'root')
            run_tree._transfer_count = 0
        log.set_stage("start")
        log.section('程序开始')
        log.line(f"执行时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        log.line(f"任务名称: {task.taskname}")
        log.line(f"分享链接: {task.shareurl}")
        log.line(f"保存路径: {task.savepath}")
        log.line("")

        if not defer_plugins:
            try:
                with SessionLocal() as pdb:
                    sync_plugin_definitions(pdb)
                    pdb.commit()
            except Exception:
                pass
            try:
                self.db.expire_all()
            except Exception:
                pass
        external_manager = account_manager is not None
        if account_manager is None:
            account_manager = DatabaseAccountManager(self.db)
        task_data = self._task_to_dict(task)
        try:
            from app.services.magic_regex import get_enabled_magic_regex_map

            task_data["magic_regex"] = get_enabled_magic_regex_map(self.db)
        except Exception:
            task_data["magic_regex"] = {}

        try:
            from app.services.tmdb_settings import get_or_create_tmdb_setting, get_tmdb_runtime_config

            cfg = get_tmdb_runtime_config(get_or_create_tmdb_setting(self.db))
        except Exception:
            pass

        if str(getattr(task, "task_type", "") or "") == "drama":
            extra = task_data.get("extra") or {}
            runweek_mode = str(extra.get("runweek_mode") or "manual").strip().lower()
            tmdb_id = int(task_data.get("tmdb_id") or 0)
            tmdb_media_type = str(task_data.get("tmdb_media_type") or "").strip().lower()
            task_data["tmdb_configured"] = False
            task_data["tmdb_update_weekdays"] = []
            task_data["tmdb_episode_weekdays"] = []
            if runweek_mode == "auto" and tmdb_id > 0 and tmdb_media_type == "tv":
                try:
                    from app.services.tmdb_cache import get_tmdb_detail_cached

                    configured, _detail, update_weekdays, episode_weekdays, _row = get_tmdb_detail_cached(
                        self.db, media_type="tv", tmdb_id=tmdb_id
                    )
                    task_data["tmdb_configured"] = bool(configured)
                    task_data["tmdb_update_weekdays"] = update_weekdays or []
                    task_data["tmdb_episode_weekdays"] = episode_weekdays or []
                except Exception:
                    task_data["tmdb_configured"] = False
                    task_data["tmdb_update_weekdays"] = []
                    task_data["tmdb_episode_weekdays"] = []

        if init_account_for_task:
            account_manager.init_for_tasks([task_data])
        default_adapter = account_manager.get_default_adapter()
        plugins = []
        should_defer_plugins = bool(defer_plugins) or str(task_data.get("task_type") or "") == "drama"
        if not should_defer_plugins:
            registry = PluginRegistry(self.db)
            log.set_stage("load_plugins")
            # log.section("载入插件")
            plugins = registry.load_active_plugins()
            if plugins:
                # log.line("启用插件: " + ", ".join([p["definition"].plugin_key for p in plugins]))
                for item in plugins:
                    definition = item.get("definition")
                    config = item.get("config")
                    instance = item.get("instance")
                    key = getattr(definition, "plugin_key", None) or ""
                    rs = getattr(config, "runtime_status", None)
                    err = getattr(config, "last_error", None)
                    active = bool(getattr(instance, "is_active", False))
                    meta = []
                    if rs:
                        meta.append(f"status={rs}")
                    meta.append(f"is_active={'Y' if active else 'N'}")
                    if err:
                        meta.append(f"error={str(err)}")
                    # log.line(f"- {key} " + " ".join(meta))
            else:
                log.line("启用插件: (无)")
            log.set_stage("plugin_task_before")
            # log.section("插件前置")
            task_list = PluginHookRunner.task_before(plugins, [task_data], default_adapter, emit_line=log.line)
            task_data = task_list[0] if task_list else task_data
        adapter = account_manager.get_adapter_for_task(task_data)
        if adapter is None and external_manager:
            try:
                fallback_manager = DatabaseAccountManager(self.db)
                fallback_manager.init_for_tasks([task_data])
                account_manager = fallback_manager
                adapter = account_manager.get_adapter_for_task(task_data)
            except Exception:
                adapter = None
        started_at = log.started_at if run_tree is not None else datetime.now()
        task_id = int(getattr(task, "id", 0) or 0)
        snapshot_row = None
        source_time_warning = None

        if adapter is None:
            log.set_stage("select_account")
            log.section("验证账户")
            log.line("FAIL: 没有可用的驱动账号")
            log.set_stage("end")
            execution = TaskExecution(
                task_id=task_id,
                status='failed',
                started_at=started_at,
                finished_at=datetime.now(),
                message='没有可用的驱动账号',
                tree_summary=str(run_tree) if run_tree is not None and run_tree._transfer_count else None,
                stage=log.stage,
                run_log=log.render(),
                adapter_snapshot=json.dumps({}, ensure_ascii=False),
                plugins_snapshot=json.dumps([], ensure_ascii=False),
            )
            execution._tmdb_skips = log.tmdb_skips
            if run_tree is not None:
                execution._has_new_files = bool(run_tree._transfer_count)
                if keep_runtime_tree:
                    execution._runtime_tree = run_tree
            if not persist_execution:
                execution.id = 0
                return execution
            self.db.add(execution)
            self.db.flush()
            return execution

        try:
            log.set_stage("validate_account")
            log.section("验证账户")
            if task_data.get('task_type') == 'drama' and not str(task_data.get('shareurl') or '').strip():
                if not auto_update_enabled(task_data.get('extra') or {}):
                    raise SkipTask('请填写分享链接或开启自动换链。')
                if not task_data.get('account_name') or adapter.account_name != task_data['account_name']:
                    raise SkipTask('分享链接留空时，请选择可用的网盘账号。')
            if not getattr(adapter, 'is_active', False):
                adapter.init()
            log.line(f"OK: 账户 '{getattr(adapter, 'nickname', '')}' ({getattr(adapter, 'DRIVE_TYPE', '')}) 已就绪")
            if task_data.get('task_type') == 'drama':
                log.set_stage("execute_drama")
                log.section("转存任务")
                if batch:
                    batch.prepare(task, adapter, task_data)
                runner = DramaTaskExecutor(adapter=adapter, task_data=task_data, log=log, share_cache=share_cache,
                                           progress=progress)
                try:
                    tree = runner.execute(db=self.db, task=task, tree=run_tree)
                finally:
                    task_data.pop('_aggregate_batch', None)
            else:
                log.set_stage("execute_generic")
                log.section("转存任务")
                tree = self._execute_with_adapter(adapter, task_data)
            has_new_files = bool(run_tree is not None and run_tree._transfer_count)
            if keep_runtime_tree:
                task._runtime_tree = tree
            setattr(task, "_runtime_task_data", task_data)
            setattr(task, "_runtime_adapter", adapter)
            task._runtime_has_new_files = has_new_files
            if not defer_plugins:
                if str(task_data.get("task_type") or "") == "drama":
                    if not has_new_files:
                        log.set_stage("plugin_run")
                        log.section("插件执行")
                        log.line("跳过: 本次无新增文件")
                    else:
                        registry = PluginRegistry(self.db)
                        log.set_stage("load_plugins")
                        plugins = registry.load_active_plugins()
                        if batch:
                            plugins = [p for p in plugins if p['definition'].plugin_key != 'auto_unarchive']
                        log.set_stage("plugin_run")
                        log.section("插件执行")
                        if not plugins:
                            log.line("无可执行插件")
                        else:
                            for item in plugins:
                                definition = item.get("definition")
                                instance = item.get("instance")
                                key = getattr(definition, "plugin_key", None) or ""
                                if not bool(getattr(instance, "is_active", False)):
                                    log.line(f"SKIP: {key}（is_active=false）")
                                    continue
                                if not hasattr(instance, "run"):
                                    log.line(f"SKIP: {key}（缺少 run）")
                                    continue
                                log.line(f"RUN: {key}")
                        task_data = PluginHookRunner.run(plugins, task_data, adapter, tree, emit_line=log.line)
                        log.set_stage("plugin_task_after")
                        log.section("插件收尾")
                        log.line("说明: task_after 为可选钩子，缺少 task_after 不影响插件在“插件执行(run)”阶段运行。")
                        if plugins:
                            for item in plugins:
                                definition = item.get("definition")
                                instance = item.get("instance")
                                key = getattr(definition, "plugin_key", None) or ""
                                if not bool(getattr(instance, "is_active", False)):
                                    log.line(f"SKIP: {key}（is_active=false）")
                                    continue
                                if not hasattr(instance, "task_after"):
                                    log.line(f"INFO: {key}（无 task_after）")
                                    continue
                                log.line(f"RUN: {key}（task_after）")
                        PluginHookRunner.task_after(plugins, [task_data], default_adapter or adapter, emit_line=log.line)
                else:
                    log.set_stage("plugin_run")
                    log.section("插件执行")
                    if not plugins:
                        log.line("无可执行插件")
                    else:
                        for item in plugins:
                            definition = item.get("definition")
                            instance = item.get("instance")
                            key = getattr(definition, "plugin_key", None) or ""
                            if not bool(getattr(instance, "is_active", False)):
                                # log.line(f"SKIP: {key}（is_active=false）")
                                continue
                            if not hasattr(instance, "run"):
                                log.line(f"SKIP: {key}（缺少 run）")
                                continue
                            log.line(f"RUN: {key}")
                    task_data = PluginHookRunner.run(plugins, task_data, adapter, tree, emit_line=log.line)
                    log.set_stage("plugin_task_after")
                    log.section("插件收尾")
                    log.line("说明: task_after 为可选钩子，缺少 task_after 不影响插件在“插件执行(run)”阶段运行。")
                    if plugins:
                        for item in plugins:
                            definition = item.get("definition")
                            instance = item.get("instance")
                            key = getattr(definition, "plugin_key", None) or ""
                            if not bool(getattr(instance, "is_active", False)):
                                # log.line(f"SKIP: {key}（task_after, is_active=false）")
                                continue
                            if not hasattr(instance, "task_after"):
                                log.line(f"INFO: {key}（无 task_after）")
                                continue
                            log.line(f"RUN: {key}（task_after）")
                    PluginHookRunner.task_after(plugins, [task_data], default_adapter or adapter, emit_line=log.line)
            if persist_execution and task_id > 0:
                snapshot_row = self._capture_snapshot(task, task_data, adapter, log)
                if snapshot_row and has_new_files:
                    latest = str(snapshot_row.saved_latest_name or '').strip()
                    source_time_warning = update_file_min_date(
                        self.db, task, snapshot_row, log.line, progress, runner.source_days.get(latest))
            if run_tree is not None:
                log.line(f'本次累计转存：{run_tree._transfer_count} 个文件')
            log.set_stage("end")
            log.section("程序结束")
            finished_at_local = datetime.now()
            duration_s = (finished_at_local - log.started_at).total_seconds()
            log.line(f"状态: success")
            log.line(f"运行时长: {duration_s:.2f}s")
            allow_once = bool((task_data.get("extra") or {}).get("allow_once"))
            if (
                persist_execution
                and task_id > 0
                and str(task_data.get("task_type") or "") == "drama"
                and allow_once
                and bool(getattr(task, "enabled", False))
            ):
                task.enabled = False
                self.db.flush()
                log.line("运行一次: 本次执行成功，已自动禁用任务")
            payload = ExecutionPayload(
                status='success',
                message='执行完成',
                tree_summary=str(tree),
                stage=log.stage,
                run_log=log.render(),
                adapter_snapshot={
                    'name': getattr(adapter, 'nickname', ''),
                    'drive_type': getattr(adapter, 'DRIVE_TYPE', ''),
                    'active': bool(getattr(adapter, 'is_active', False)),
                },
                plugins_snapshot=[
                    {
                        'plugin_key': item['definition'].plugin_key,
                        'enabled': item['config'].enabled,
                        'runtime_status': item['config'].runtime_status,
                    }
                    for item in plugins
                ],
            )
        except Exception as exc:
            status = 'skipped' if isinstance(exc, SkipTask) else 'failed'
            stage = log.stage or "unknown"
            message = str(exc).strip() or type(exc).__name__
            if persist_execution and task_id and run_tree is not None and run_tree._transfer_count and snapshot_row is None:
                log.line(f'已完成 {run_tree._transfer_count} 个文件，停止后续批次并刷新实际进度')
                snapshot_row = self._capture_snapshot(task, task_data, adapter, log)

            try:
                logger.exception(
                    "任务执行异常 task_id=%s task_uid=%s task_type=%s stage=%s err=%s",
                    task_id,
                    str(getattr(task, "task_uid", "") or ""),
                    str(getattr(task, "task_type", "") or ""),
                    stage,
                    message,
                )
            except Exception:
                pass
            log.section("异常")
            log.line(f"阶段={stage}: {message}")

            log.set_stage(stage)
            log.section("程序结束")
            finished_at_local = datetime.now()
            duration_s = (finished_at_local - log.started_at).total_seconds()
            log.line(f"状态: {status}")
            log.line(f"运行时长: {duration_s:.2f}s")
            payload = ExecutionPayload(
                status=status,
                message=f"阶段={stage}：{message}",
                tree_summary=str(run_tree) if run_tree is not None and run_tree._transfer_count else None,
                stage=stage,
                run_log=log.render(),
                adapter_snapshot={
                    'name': getattr(adapter, 'nickname', ''),
                    'drive_type': getattr(adapter, 'DRIVE_TYPE', ''),
                    'active': bool(getattr(adapter, 'is_active', False)),
                },
                plugins_snapshot=[
                    {
                        'plugin_key': item['definition'].plugin_key,
                        'enabled': item['config'].enabled,
                        'runtime_status': item['config'].runtime_status,
                    }
                    for item in plugins
                ],
            )

        execution = TaskExecution(
            task_id=task_id,
            status=payload.status,
            started_at=started_at,
            finished_at=datetime.now(),
            tree_summary=payload.tree_summary,
            message=payload.message,
            stage=payload.stage,
            run_log=payload.run_log,
            adapter_snapshot=json.dumps(payload.adapter_snapshot, ensure_ascii=False),
            plugins_snapshot=json.dumps(payload.plugins_snapshot, ensure_ascii=False),
        )
        execution._tmdb_skips = log.tmdb_skips
        execution._tv_skips = log.tv_skips
        execution._suspect_folders = log.suspect_folders
        execution._source_time_warning = source_time_warning
        if run_tree is not None:
            task._runtime_has_new_files = bool(run_tree._transfer_count)
            if keep_runtime_tree:
                task._runtime_tree = run_tree
        if not persist_execution:
            execution.id = 0
            setattr(execution, "_has_new_files", bool(getattr(task, "_runtime_has_new_files", False)))
            if keep_runtime_tree:
                setattr(execution, "_runtime_tree", getattr(task, "_runtime_tree", None))
            setattr(execution, "_runtime_task_data", getattr(task, "_runtime_task_data", None))
            setattr(execution, "_runtime_adapter", getattr(task, "_runtime_adapter", None))
            return execution
        self.db.add(execution)
        self.db.flush()
        if snapshot_row is not None:
            snapshot_row.task_execution_id = execution.id
            self.db.flush()
        setattr(execution, "_has_new_files", bool(getattr(task, "_runtime_has_new_files", False)))
        if keep_runtime_tree:
            setattr(execution, "_runtime_tree", getattr(task, "_runtime_tree", None))
        setattr(execution, "_runtime_task_data", getattr(task, "_runtime_task_data", None))
        setattr(execution, "_runtime_adapter", getattr(task, "_runtime_adapter", None))
        return execution
