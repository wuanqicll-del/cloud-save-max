"""Coordinate two ordinary drama runs without changing the saved task's drive or progress."""
from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace

from sqlalchemy import select
from treelib import Tree

from app.extensions.runtime.account_manager import DatabaseAccountManager
from app.extensions.runtime.adapter_registry import AdapterRegistry
from app.extensions.runtime.execution_log import ExecutionLog
from app.extensions.plugins.auto_unarchive import Auto_unarchive
from app.models.plugin_definition import PluginDefinition
from app.models.task_execution import TaskExecution
from app.services import aggregate_sync
from app.services.drama_share_autoupdate import _load_tmdb_context
from app.services.drama_update_progress import resolve_tmdb_latest_aired_episode
from app.services.task_savepath_snapshot import _resolve_dir_fid, fetch_savepath_files, resolve_saved_latest_progress


class _Batch:
    def __init__(self, db, task, state, log):
        self.db, self.task, self.state, self.log = db, task, state, log
        self.extra = json.loads(task.extra_json)
        self.extra.pop('_aggregate_pending', None)
        self.drive = '115'
        self.snapshot = None
        self.primary_files = []
        self.season = self.latest = None
        self.tree = Tree()
        self.tree.create_node(task.taskname, 'root')
        self.selected = None
        self.primary_adapter = None

    def leg(self, drive):
        self.drive = drive
        self.log.section('115 追剧' if drive == '115' else '夸克补集')
        leg = SimpleNamespace(**{c.name: getattr(self.task, c.name) for c in self.task.__table__.columns})
        leg._aggregate_drive = drive
        leg._aggregate_batch = self
        if steps := self.state.get('size_steps'):
            addition = json.loads(leg.addition_json or '{}')
            addition['min_size'] = steps[0]
            leg.addition_json = json.dumps(addition, ensure_ascii=False)
        leg.extra_json = json.dumps(self.extra, ensure_ascii=False)
        if not leg.shareurl or AdapterRegistry.detect_drive_type(leg.shareurl) != drive:
            leg.shareurl = ''
        if drive == 'quark':
            leg.account_name = self.extra['quark_account_name']
            leg.savepath = self.extra['quark_savepath']
        return leg

    def _progress(self, season, episode):
        if self.season and season and season != self.season:
            season, episode = self.season, 0
        self.snapshot = SimpleNamespace(saved_latest_season=season, saved_latest_episode=episode)
        self.current._aggregate_snapshot = self.snapshot

    def _primary(self):
        row = aggregate_sync.primary_snapshot(self.db, self.task, self.primary_adapter)
        self.primary_files = json.loads(row.files_json)
        self._progress(row.saved_latest_season, row.saved_latest_episode)
        if self.caught_up:
            from app.extensions.runtime.task_executor import update_file_min_date
            update_file_min_date(self.db, self.task, row, self.log.line)

    def prepare(self, leg, adapter, data):
        if adapter.DRIVE_TYPE != self.drive or adapter.account_name != leg.account_name:
            raise RuntimeError('聚合追剧指定账号不可用')
        if self.drive == '115':
            self.primary_adapter = adapter
        self.current = leg
        leg._aggregate_snapshot = self.snapshot
        data['_aggregate_batch'] = self

    def refresh_initial(self):
        if self.snapshot is None:
            context = _load_tmdb_context(self.db, self.task)
            if context:
                self.season, self.latest, _ = resolve_tmdb_latest_aired_episode(context.detail)
            self._primary()

    @property
    def caught_up(self):
        return self.latest and self.snapshot and (self.snapshot.saved_latest_episode or 0) >= self.latest

    def accepts_season(self, season):
        return not self.season or season == self.season

    def record_plan(self, plan):
        # A restart between the cloud write and its acknowledgement must not lose this batch.
        self.state['intent'] = {'drive': self.drive, 'names': [item.target_name for item in plan]}
        if self.drive == 'quark':
            archives = [item.target_name for item in plan if Auto_unarchive.is_archive(item.origin_name)
                        or Auto_unarchive.is_archive(item.target_name)]
            if archives:
                self.state['intent']['archives'] = archives
        aggregate_sync.checkpoint(self.db, self.task, self.state)

    def _quark_files(self, leg, adapter, intent):
        names = intent['names']
        archives = intent.get('archives') or [n for n in names if Auto_unarchive.is_archive(n)]
        if archives:
            definition = self.db.scalar(select(PluginDefinition).where(PluginDefinition.plugin_key == 'auto_unarchive',
                                                                        PluginDefinition.installed.is_(True)))
            config = definition.config if definition else None
            if config and config.enabled:
                plugin = Auto_unarchive(**{**Auto_unarchive.default_config, **json.loads(config.config_json or '{}')})
                from app.extensions.runtime.task_executor import TaskExecutor
                data = TaskExecutor._task_to_dict(leg)
                if plugin.is_active and plugin.enabled_for(data):
                    self.log.set_stage('auto_unarchive')
                    self.log.section('夸克自动解压')
                    target = _resolve_dir_fid(adapter, leg.savepath)
                    if not target:
                        raise RuntimeError('未确认夸克解压保存目录')
                    result = plugin.extract_batch(data, adapter, target, intent, archives,
                        lambda: aggregate_sync.checkpoint(self.db, self.task, self.state))
                    self.log.line(f'已核对 {len(archives)} 个压缩包，本次得到 {len(result)} 个待传输文件')
                    return result
            if intent.get('unarchive'):
                raise RuntimeError('自动解压尚未完成，请先恢复插件配置')
        return {f['file_name']: f.get('size') for f in fetch_savepath_files(adapter, leg.savepath)
                if f['file_name'] in names}

    def collected(self, leg, adapter, tree):
        intent = self.state.get('intent')
        if not intent:
            return
        names = intent['names']
        if self.drive == '115':
            self._primary()
            found = {f['file_name']: f.get('size') for f in self.primary_files if f['file_name'] in names}
        else:
            found = self._quark_files(leg, adapter, intent)
        if not intent.get('unarchive') and len(found) != len(names):
            raise RuntimeError('保存目录尚未确认全部转存文件，本次不触发后续同步')
        if self.drive == '115':
            self.state['primary'].extend(found)
        else:
            self.state['files'].update(found)
            staged = [dict(file_name=name, size=size) for name, size in self.state['files'].items()]
            season, episode, _ = resolve_saved_latest_progress(self.db, task_uid=self.task.task_uid, files=staged)
            self._progress(season, episode)
        self.state.pop('intent')
        aggregate_sync.checkpoint(self.db, self.task, self.state)
        self.selected = self.selected or leg.shareurl
        for node in tree.children('root'):
            if node.data:
                self.tree.create_node(node.tag, parent='root', data=node.data)

    def reconcile(self, manager):
        intent = self.state.get('intent')
        if not intent:
            return
        leg = self.leg(intent['drive'])
        payload = {'account_name': leg.account_name, 'shareurl': leg.shareurl}
        manager.init_for_tasks([payload])
        adapter = manager.get_adapter_for_task(payload)
        if not adapter or adapter.DRIVE_TYPE != self.drive or adapter.account_name != leg.account_name:
            raise RuntimeError('恢复时无法确认原网盘账号')
        if self.drive == '115':
            self.primary_adapter = adapter
            files = json.loads(aggregate_sync.primary_snapshot(self.db, self.task, adapter).files_json)
            self.state['primary'].extend(f['file_name'] for f in files if f['file_name'] in intent['names'])
        else:
            self.state['files'].update(self._quark_files(leg, adapter, intent))
        self.state.pop('intent')


def continue_after_library(db, task, state):
    from app.extensions.runtime.task_executor import TaskExecutor
    from app.services.notifications.sender import send_runtime
    from app.services.notifications.task_notify import DRAMA_NOTIFY_TITLE, build_task_section

    scheduled = state['scheduled']
    log = ExecutionLog()
    log.line('上轮已入库，尚未确认追平，降低最小文件大小后重新执行')
    for execution in iter_aggregate(TaskExecutor(db), task, log, None, scheduled, scheduled, state=state):
        db.commit()
        try:
            section, notify = build_task_section(task, execution)
            if notify:
                send_runtime(db, DRAMA_NOTIFY_TITLE, section)
                db.commit()
        except Exception:
            db.rollback()
        if scheduled and execution.status == 'success' and execution._has_new_files:
            from app.extensions.runtime.task_scheduler import run_drama_plugins
            run_drama_plugins([execution])


def iter_aggregate(executor, task, log, manager, defer_plugins, keep_runtime_tree, *, state=None):
    if state is None:
        state = aggregate_sync.claim(executor.db, task, scheduled=defer_plugins)
    while True:
        if state and (steps := state.get('size_steps')):
            log.line(f'本轮最小文件大小：{steps[0]}')
        execution, state = _run_round(executor, task, log, manager, defer_plugins, keep_runtime_tree, state)
        execution._tmdb_skips = log.tmdb_skips
        yield execution
        if not state:
            return
        log = ExecutionLog(emit_line=log.emit_line, emit_stage=log.emit_stage, emit_progress=log.emit_progress)
        log.line('尚未确认追平，降低最小文件大小后重新执行')


def _run_round(executor, task, log, manager, defer_plugins, keep_runtime_tree, state):
    db = executor.db
    next_state = None
    status, message = 'success', '聚合追剧完成'
    queue = False
    batch = None
    if state is None:
        paused = json.loads(task.extra_json).get('aggregate_sync_paused')
        status, message = 'skipped', '聚合同步已暂停，跳过本次转存' if paused else '上次聚合任务尚未结束，跳过本次执行'
    else:
        try:
            if state['stage'] == 'transfer':
                manager = manager or DatabaseAccountManager(db)
                batch = _Batch(db, task, state, log)
                batch.reconcile(manager)
                if not state['files'] and not state['primary']:
                    for drive in ('115', 'quark'):
                        leg = batch.leg(drive)
                        result = executor.run_task(leg, log=log, persist_execution=False, account_manager=manager,
                                                   defer_plugins=defer_plugins, keep_runtime_tree=keep_runtime_tree)
                        if result.status != 'success':
                            if drive == '115' and batch.snapshot and result.stage in ('share_parse', 'get_stoken', 'fetch_share_items'):
                                log.line('115 分享不可用，尝试夸克补集')
                                continue
                            status, message = result.status, result.message
                            break
                        if batch.caught_up:
                            break
                if batch.selected and batch.extra.get('auto_update_shareurl', batch.extra.get('auto_update_115_shareurl', True)):
                    task.shareurl = batch.selected
                if state.get('intent'):
                    raise RuntimeError(message)
                if state['files']:
                    state['stage'] = 'download'
                elif state['primary']:
                    state['stage'] = 'library'
            queue = state['stage'] != 'transfer'
            if queue:
                if status != 'success':
                    state.pop('size_steps', None)
                state['queued'] = True
                log.line('已安排后台同步：' + {'download': '下载 → 上传 → 入库', 'upload': '上传 → 入库', 'library': '入库'}[state['stage']])
                aggregate_sync.checkpoint(db, task, state)
            elif status == 'success':
                next_state = aggregate_sync.finish_round(db, task, state)
            else:
                aggregate_sync.checkpoint(db, task, None)
        except Exception as exc:
            db.rollback()
            status, message = 'failed', str(exc) or type(exc).__name__
            state.update(status='failed', message='等待下次执行核对转存结果')
            aggregate_sync.checkpoint(db, task, state)
            queue = False
    log.line(message)
    execution = TaskExecution(task_id=task.id, status=status, message=message, stage='aggregate',
                              started_at=log.started_at, finished_at=datetime.now(), run_log=log.render(),
                              tree_summary=str(batch.tree) if batch else None, adapter_snapshot='{}', plugins_snapshot='[]')
    execution._aggregate = True
    execution._has_new_files = bool(batch and batch.tree.size() > 1)
    if keep_runtime_tree and batch:
        execution._runtime_tree = batch.tree
        execution._runtime_adapter = batch.primary_adapter
        execution._runtime_task_data = executor._task_to_dict(task)
        if steps := state.get('size_steps'):
            execution._runtime_task_data['addition']['min_size'] = steps[0]
    db.add(execution)
    db.flush()
    if queue:
        db.commit()
        # A failed transfer may still have files to sync; the parent already owns that alert.
        aggregate_sync.submit(task.id, state['attempt_id'], notify_failure=status != 'failed')
    return execution, next_state
