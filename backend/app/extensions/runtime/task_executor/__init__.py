from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session
from treelib import Tree

from app.core.errors import bad_request
from app.extensions.runtime.account_manager import DatabaseAccountManager
from app.extensions.runtime.drama_executor import DramaTaskExecutor, SkipTask
from app.extensions.runtime.execution_log import ExecutionLog
from app.models.task import Task
from app.models.task_execution import TaskExecution
from app.services.drama.autoupdate import auto_update_enabled
from app.services.drama.filters import ShareDirectoryCache
from app.services.drama.activity import running_drama
from app.services.drama.progress import AiredProgress, load_aired_progress, update_file_min_date

from .plugins import before_task, finish_task, refresh_plugins
from .preparation import prepare_task, select_adapter
from .records import account_unavailable, record_execution


logger = logging.getLogger(__name__)


class TaskExecutor:
    def __init__(self, db: Session):
        self.db = db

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
        from app.services.drama.snapshots import capture_and_upsert_snapshot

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
        with running_drama(self.db, task):
            yield from self._iter_runs(task, **options)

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
            refresh_plugins(self.db)
        external_manager = account_manager is not None
        if account_manager is None:
            account_manager = DatabaseAccountManager(self.db)
        task_data = prepare_task(self.db, task)
        if init_account_for_task:
            account_manager.init_for_tasks([task_data])
        default_adapter = account_manager.get_default_adapter()
        plugins = []
        if not defer_plugins and str(task_data.get('task_type') or '') != 'drama':
            plugins, task_data = before_task(self.db, log, task_data, default_adapter)
        adapter = select_adapter(self.db, account_manager, task_data, external=external_manager)
        started_at = log.started_at if run_tree is not None else datetime.now()
        task_id = int(getattr(task, "id", 0) or 0)
        snapshot_row = None
        source_time_warning = None

        if adapter is None:
            return account_unavailable(self.db, task_id, started_at, log, run_tree, keep_runtime_tree, persist_execution)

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
                task_data = finish_task(self.db, log, plugins, task_data, adapter, default_adapter, tree,
                                        has_new_files=has_new_files, batch=batch)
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
            status = 'success'
            message = '执行完成'
            tree_summary = str(tree)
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
            message = f"阶段={stage}：{message}"
            tree_summary = str(run_tree) if run_tree is not None and run_tree._transfer_count else None

        return record_execution(
            self.db, task, task_id, started_at, log, status=status, message=message, tree_summary=tree_summary,
            adapter=adapter, plugins=plugins, source_time_warning=source_time_warning, run_tree=run_tree,
            keep_runtime_tree=keep_runtime_tree, persist_execution=persist_execution, snapshot_row=snapshot_row,
        )
