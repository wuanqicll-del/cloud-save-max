from __future__ import annotations

import json
import logging
import traceback
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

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
from app.services.drama_share_autoupdate import is_auto_update_task, resolve_drama_shareurl_update
from app.services.drama_sizes import caught_up, task_sizes


logger = logging.getLogger(__name__)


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


def update_file_min_date(db, task, snapshot_row, emit_line):
    try:
        import json as _json
        _raw_addition = getattr(task, "addition_json", None)
        addition = dict(_json.loads(_raw_addition) if _raw_addition else {})
        _auto_upd = str(addition.get("auto_update_file_min_date") or "").strip()
        if _auto_upd == "1" and snapshot_row is not None:
            from app.services.task_savepath_snapshot import resolve_saved_latest_progress
            from app.services.drama_update_progress import resolve_tmdb_latest_aired_episode
            from app.services.tmdb_cache import get_tmdb_detail_cached
            files = list(_json.loads(getattr(snapshot_row, "files_json", None) or "[]") or [])
            if files:
                saved_season, saved_episode, latest_name = resolve_saved_latest_progress(
                    db,
                    task_uid=str(getattr(task, "task_uid", "") or "").strip(),
                    files=files,
                )
                if latest_name and saved_season is not None and saved_episode is not None:
                    # 检查是否达到TMDB最新集数
                    tmdb_id = int(getattr(task, "tmdb_id", 0) or 0)
                    tmdb_media_type = str(getattr(task, "tmdb_media_type", "") or "").strip().lower()
                    if tmdb_id > 0 and tmdb_media_type == "tv":
                        configured, tmdb_detail, _u, _e, _r = get_tmdb_detail_cached(db, media_type="tv", tmdb_id=tmdb_id)
                        if isinstance(tmdb_detail, dict):
                            tmdb_latest_season, tmdb_latest_episode, _ = resolve_tmdb_latest_aired_episode(tmdb_detail)
                            if tmdb_latest_season is not None and tmdb_latest_episode is not None:
                                if (int(saved_season) or 0, int(saved_episode)) >= (int(tmdb_latest_season) or 1, int(tmdb_latest_episode)):
                                    matched = [f for f in files if str(f.get("file_name") or "").strip() == str(latest_name).strip()]
                                    if matched:
                                        file_time = str(matched[0].get("updated_at") or "").strip()
                                        if file_time:
                                            try:
                                                _ts = int(file_time)
                                                if _ts > 1e12:
                                                    _ts = _ts / 1000
                                                _date_str = datetime.utcfromtimestamp(_ts).strftime("%Y-%m-%d")
                                            except Exception:
                                                _date_str = ""
                                            if _date_str:
                                                old_date = str(addition.get("file_min_date") or "").strip()
                                                addition["file_min_date"] = _date_str
                                                task.addition_json = _json.dumps(addition, ensure_ascii=False)
                                                db.commit()
                                                emit_line(f"自动更新文件时间过滤: {old_date or '(无)'} -> {_date_str}")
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

    def _execute_drama_task(self, adapter: Any, task_data: dict[str, Any], log: ExecutionLog | None) -> Tree:
        executor = DramaTaskExecutor(adapter=adapter, task_data=task_data, log=log)
        tree = executor.execute()
        try:
            setattr(tree, "_transfer_count", int(getattr(executor, "transfer_count", 0) or 0))
        except Exception:
            pass
        return tree

    def run_task(self, task: Task, **options) -> TaskExecution:
        for execution in self.iter_runs(task, **options):
            pass
        return execution

    def iter_runs(self, task: Task, *, log=None, persist_execution=True, account_manager=None,
                  init_account_for_task=True, defer_plugins=False, keep_runtime_tree=False):
        if not task.enabled:
            raise bad_request('TASK_DISABLED', '任务已禁用')
        log = log or ExecutionLog()
        drama = task.task_type == 'drama' and not getattr(task, '_aggregate_batch', None)
        extra = json.loads(task.extra_json or '{}') if drama else {}
        if extra.get('aggregate'):
            if not persist_execution or not task.id:
                raise bad_request('AGGREGATE_SAVE_FIRST', '请先保存聚合任务再执行')
            from app.extensions.runtime.aggregate_drama import iter_aggregate
            yield from iter_aggregate(self, task, log, account_manager, defer_plugins, keep_runtime_tree)
            return

        steps = task_sizes(task) if drama else []
        multi = persist_execution and len(steps) > 1
        for index, size in enumerate(steps if multi else [None]):
            if index:
                log = ExecutionLog(emit_line=log.emit_line, emit_stage=log.emit_stage, emit_progress=log.emit_progress)
                log.line('尚未确认追平，降低最小文件大小后重新执行')
            result = self._run_once(task, log=log, persist_execution=persist_execution, account_manager=account_manager,
                                    init_account_for_task=init_account_for_task, defer_plugins=defer_plugins,
                                    keep_runtime_tree=keep_runtime_tree, min_size_override=size)
            if not multi or result.status != 'success':
                yield result
                return
            self.db.commit()
            self.db.refresh(task)
            done = not task.enabled or index + 1 == len(steps) or caught_up(self.db, task)
            if done and extra.get('allow_once'):
                task.enabled = False
                self.db.flush()
            yield result
            if done:
                return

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
        _auto_update_depth: int = 0,
        _tried_shareurls: set[str] | None = None,
        _fallback_candidates: list[dict] | None = None,
        min_size_override: str | None = None,
    ) -> TaskExecution:
        if not task.enabled:
            raise bad_request('TASK_DISABLED', '任务已禁用')

        log = log or ExecutionLog()
        batch = getattr(task, '_aggregate_batch', None)
        if min_size_override is not None:
            log.line(f'本轮最小文件大小：{min_size_override}')
        log.set_stage("start")
        log.section("程序开始")
        log.line(f"执行时间: {log.started_at.strftime('%Y-%m-%d %H:%M:%S')}")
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
        if min_size_override is not None:
            task_data['addition']['min_size'] = min_size_override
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
        started_at = datetime.now()
        task_id = int(getattr(task, "id", 0) or 0)
        snapshot_row = None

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
                stage=log.stage,
                run_log=log.render(),
                adapter_snapshot=json.dumps({}, ensure_ascii=False),
                plugins_snapshot=json.dumps([], ensure_ascii=False),
            )
            execution._tmdb_skips = log.tmdb_skips
            if not persist_execution:
                execution.id = 0
                return execution
            self.db.add(execution)
            self.db.flush()
            return execution

        try:
            autoupdate_db_changed = False
            log.set_stage("validate_account")
            log.section("验证账户")
            if not getattr(adapter, 'is_active', False):
                adapter.init()
            log.line(f"OK: 账户 '{getattr(adapter, 'nickname', '')}' ({getattr(adapter, 'DRIVE_TYPE', '')}) 已就绪")
            if task_data.get('task_type') == 'drama':
                log.set_stage("execute_drama")
                log.section("转存任务")
                if batch:
                    batch.prepare(task, adapter, task_data)
                tree = self._execute_drama_task(adapter, task_data, log)
                if batch:
                    task_data.pop('_aggregate_batch', None)
                    batch.collected(task, adapter, tree)
            else:
                log.set_stage("execute_generic")
                log.section("转存任务")
                tree = self._execute_with_adapter(adapter, task_data)
            has_new_files = False
            if str(task_data.get("task_type") or "") == "drama":
                transfer_count = None
                if hasattr(tree, "_transfer_count"):
                    try:
                        transfer_count = int(getattr(tree, "_transfer_count") or 0)
                    except Exception:
                        transfer_count = 0
                if transfer_count is None:
                    try:
                        transfer_count = int(getattr(tree, "size", lambda: 0)() > 1)
                    except Exception:
                        transfer_count = 0
                has_new_files = bool(transfer_count)
            if keep_runtime_tree:
                setattr(task, "_runtime_tree", tree)
            setattr(task, "_runtime_task_data", task_data)
            setattr(task, "_runtime_adapter", adapter)
            setattr(task, "_runtime_has_new_files", has_new_files)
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
                try:
                    from app.services.task_savepath_snapshot import capture_and_upsert_snapshot
                    account_name = str(getattr(adapter, "account_name", "") or getattr(task, "account_name", "") or "").strip()
                    snapshot_row = capture_and_upsert_snapshot(
                        self.db,
                        task_uid=str(getattr(task, "task_uid", "") or "").strip(),
                        savepath=task_data.get("savepath"),
                        adapter=adapter,
                        account_name=account_name,
                        emit_line=log.line,
                    )
                    if snapshot_row is not None:
                        self.db.commit()
                        try:
                            self.db.refresh(snapshot_row)
                        except Exception:
                            pass
                except Exception:
                    snapshot_row = None
                update_file_min_date(self.db, task, snapshot_row, log.line)
            if str(task_data.get("task_type") or "") == "drama" and is_auto_update_task(self.db, task, respect_toggle=True):
                log.set_stage("shareurl_autoupdate_after")
                log.section("自动换链")
                if _tried_shareurls is None:
                    _tried_shareurls = set()
                if _fallback_candidates is None:
                    _fallback_candidates = []
                try:
                    update_result = resolve_drama_shareurl_update(self.db, task, respect_toggle=True, tried_shareurls=_tried_shareurls,
                                                                fallback_candidates=_fallback_candidates, min_size_override=min_size_override)
                    autoupdate_db_changed = bool(update_result.get("db_changed"))
                    if bool(update_result.get("updated")):
                        season = update_result.get("season")
                        episode = update_result.get("episode")
                        se = ""
                        if season is not None and episode is not None:
                            se = f" S{int(season):02d}E{int(episode):02d}"
                        log.line(
                            "OK: 自动换链成功"
                            f"{se} old={str(update_result.get('old_shareurl') or '').strip()}"
                            f" new={str(update_result.get('new_shareurl') or '').strip()}"
                        )
                    elif bool(update_result.get("checked")):
                        reason = str(update_result.get("reason") or "未找到更高集数链接")
                        detail = update_result.get("reason_detail")
                        if isinstance(detail, dict) and detail:
                            log.line(f"跳过: {reason}")
                        else:
                            log.line(f"跳过: {reason}")
                    # 换链成功才递归，其他情况直接终止
                    if bool(update_result.get("updated")) and _auto_update_depth < 5:
                        try:
                            self.db.commit()
                            if not batch:
                                self.db.refresh(task)
                            log.line("换链后立即再次执行任务")
                            re_execution = self._run_once(
                                task,
                                min_size_override=min_size_override,
                                log=log if batch else ExecutionLog(tmdb_skips=log.tmdb_skips),
                                **({'defer_plugins': defer_plugins, 'keep_runtime_tree': keep_runtime_tree} if batch or min_size_override else {}),
                                persist_execution=persist_execution,
                                account_manager=account_manager,
                                init_account_for_task=False,
                                _auto_update_depth=_auto_update_depth + 1,
                                _tried_shareurls=_tried_shareurls,
                                _fallback_candidates=_fallback_candidates,
                            )
                            return re_execution
                        except Exception as re_exc:
                            log.line(f"再次执行失败: {str(re_exc).strip() or type(re_exc).__name__}")
                    elif bool(update_result.get("updated")) and _auto_update_depth >= 5:
                        log.line(f"已达最大尝试次数（5次），停止自动换链")
                except Exception as exc:
                    logger.warning(
                        "任务执行后自动换链失败 task_id=%s task_uid=%s err=%s",
                        task_id,
                        str(getattr(task, "task_uid", "") or ""),
                        str(exc),
                    )
                    log.line(f"WARN: 自动换链失败 err={str(exc).strip() or type(exc).__name__}")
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
                and min_size_override is None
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

            # 链接失效时先尝试自动换链，而不是直接失败
            if (
                status == 'failed'
                and str(task_data.get("task_type") or "") == "drama"
                and stage in {"share_parse", "get_stoken", "fetch_share_items"}
                and is_auto_update_task(self.db, task, respect_toggle=True)
                and _auto_update_depth < 5
            ):
                if _tried_shareurls is None:
                    _tried_shareurls = set()
                if _fallback_candidates is None:
                    _fallback_candidates = []
                try:
                    log.section("链接失效自动换链")
                    log.line(f"链接失效（阶段={stage}），尝试自动换链")
                    update_result = resolve_drama_shareurl_update(self.db, task, respect_toggle=True, tried_shareurls=_tried_shareurls,
                                                                fallback_candidates=_fallback_candidates, min_size_override=min_size_override)
                    autoupdate_db_changed = bool(update_result.get("db_changed"))
                    if bool(update_result.get("updated")):
                        log.line(f"OK: 自动换链成功 new={str(update_result.get('new_shareurl') or '').strip()}")
                        self.db.commit()
                        if not batch:
                            self.db.refresh(task)
                        log.line("换链后立即再次执行任务")
                        re_execution = self._run_once(
                            task,
                            min_size_override=min_size_override,
                            log=log if batch else ExecutionLog(tmdb_skips=log.tmdb_skips),
                            **({'defer_plugins': defer_plugins, 'keep_runtime_tree': keep_runtime_tree} if batch or min_size_override else {}),
                            persist_execution=persist_execution,
                            account_manager=account_manager,
                            init_account_for_task=False,
                            _auto_update_depth=_auto_update_depth + 1,
                            _tried_shareurls=_tried_shareurls,
                            _fallback_candidates=_fallback_candidates,
                        )
                        return re_execution
                    else:
                        reason = str(update_result.get("reason") or "未找到可用链接")
                        log.line(f"换链未找到可用链接: {reason}")
                except Exception as au_exc:
                    log.line(f"自动换链失败: {str(au_exc).strip() or type(au_exc).__name__}")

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
                tree_summary=None,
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
