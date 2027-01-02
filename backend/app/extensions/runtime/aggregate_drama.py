"""Run the selected resource account against the primary 115 library."""
from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace

from sqlalchemy import select
from treelib import Tree

from app.extensions.runtime.account_manager import DatabaseAccountManager
from app.extensions.runtime.task_executor.preparation import task_to_dict
from app.extensions.runtime.adapter_registry import AdapterRegistry
from app.extensions.plugins.auto_unarchive import Auto_unarchive
from app.models.plugin_definition import PluginDefinition
from app.models.task_execution import TaskExecution
from app.services.aggregate import sync as aggregate_sync
from app.services.aggregate.history import start_sync_history
from app.services.drama.autoupdate import auto_update_enabled
from app.services.drama.snapshots import resolve_dir_fid, fetch_savepath_files


class _Batch:
    def __init__(self, db, task, state, log, manager, progress):
        self.db, self.task, self.state, self.log = db, task, state, log
        self.manager = manager
        self.goal = state.get('transfer_goal')
        self.extra = json.loads(task.extra_json)
        self.extra.pop('_aggregate_pending', None)
        # Existing plans store the resource account and path under the original keys.
        self.resource_account = self.extra['quark_account_name']
        self.drive = None
        self.snapshot = None
        self.primary_files = []
        self.season = progress.season
        self.tree = Tree()
        self.tree.create_node(task.taskname, 'root')
        self.tree._transfer_count = 0
        self.selected = None
        self.primary_adapter = None

    def resource_task(self):
        adapter = self.manager.get_adapter_for_task({'account_name': self.resource_account, 'shareurl': ''})
        if not adapter or adapter.account_name != self.resource_account or adapter.DRIVE_TYPE == '115':
            raise RuntimeError('聚合追剧资源账号不可用')
        self.drive = adapter.DRIVE_TYPE
        self.log.section(f'资源追剧：{self.resource_account}（{self.drive}）')
        leg = SimpleNamespace(**{c.name: getattr(self.task, c.name) for c in self.task.__table__.columns})
        leg._aggregate_drive = self.drive
        leg._aggregate_batch = self
        leg.extra_json = json.dumps(self.extra, ensure_ascii=False)
        if not leg.shareurl or AdapterRegistry.detect_drive_type(leg.shareurl) != self.drive:
            leg.shareurl = ''
        leg.account_name = self.resource_account
        leg.savepath = self.extra['quark_savepath']
        return leg

    def _progress(self, season, episode):
        if self.season and season and season != self.season:
            season, episode = self.season, 0
        self.snapshot = SimpleNamespace(saved_latest_season=season, saved_latest_episode=episode)

    def _primary_adapter(self):
        data = {'account_name': self.task.account_name, 'shareurl': ''}
        self.manager.init_for_tasks([data])
        self.primary_adapter = self.manager.get_adapter_for_task(data)
        if not self.primary_adapter:
            raise RuntimeError('无法使用指定的 115 账号')
        return self.primary_adapter

    def _primary(self):
        row = aggregate_sync.primary_snapshot(self.db, self.task, self._primary_adapter())
        self.primary_files = json.loads(row.files_json)
        self._progress(row.saved_latest_season, row.saved_latest_episode)

    def prepare(self, leg, adapter, data):
        if adapter.DRIVE_TYPE != self.drive or adapter.account_name != leg.account_name:
            raise RuntimeError('聚合追剧指定账号不可用')
        data['_aggregate_batch'] = self

    def refresh_initial(self):
        if self.snapshot is None:
            self._primary()

    def accepts_season(self, season):
        return not self.season or season == self.season

    def set_goal(self, batches):
        if self.goal:
            if (not batches or batches[0].files[0]['_episode'] != (self.goal['season'], self.goal['next'])
                    or batches[-1].files[-1]['_episode'][1] != self.goal['last']):
                raise RuntimeError('本次未能补齐上次计划的剩余集数，保留断点，暂不下载')
        elif batches:
            season, first = batches[0].files[0]['_episode']
            self.goal = dict(season=season, next=first, last=batches[-1].files[-1]['_episode'][1])

    def record_plan(self, plan):
        # A restart between the cloud write and its acknowledgement must not lose this batch.
        self.state['transfer_goal'] = self.goal
        self.state['intent'] = {'drive': self.drive, 'names': [item.target_name for item in plan],
                                'sizes': {item.target_name: item.size for item in plan if item.size}}
        if self.goal and self.goal['next'] + len(plan) - 1 == self.goal['last']:
            # Keep the original share date when a partial retry reuses the staged final episode.
            last = plan[-1]
            previous = self.state.get('last_source') or {}
            if last.fid_token or previous.get('name') != last.target_name:
                self.state['last_source'] = dict(season=self.goal['season'], episode=self.goal['last'],
                                                 name=last.target_name, day=last.source_day)
        archives = [item.target_name for item in plan if Auto_unarchive.is_archive(item.origin_name)
                    or Auto_unarchive.is_archive(item.target_name)]
        if archives:
            self.state['intent']['archives'] = archives
        aggregate_sync.checkpoint(self.db, self.task, self.state)

    def _resource_files(self, leg, adapter, intent):
        names = intent['names']
        archives = intent.get('archives') or [n for n in names if Auto_unarchive.is_archive(n)]
        if archives and self.drive in ('quark', 'uc'):
            definition = self.db.scalar(select(PluginDefinition).where(PluginDefinition.plugin_key == 'auto_unarchive',
                                                                        PluginDefinition.installed.is_(True)))
            config = definition.config if definition else None
            if config and config.enabled:
                plugin = Auto_unarchive(**{**Auto_unarchive.default_config, **json.loads(config.config_json or '{}')})
                data = task_to_dict(leg)
                if plugin.is_active and plugin.enabled_for(data):
                    self.log.set_stage('auto_unarchive')
                    self.log.section('资源盘自动解压')
                    target = resolve_dir_fid(adapter, leg.savepath)
                    if not target:
                        raise RuntimeError('未确认资源盘解压保存目录')
                    result = plugin.extract_batch(data, adapter, target, intent, archives,
                        lambda: aggregate_sync.checkpoint(self.db, self.task, self.state))
                    self.log.line(f'已核对 {len(archives)} 个压缩包，本次得到 {len(result)} 个待传输文件')
                    return result
            if intent.get('unarchive'):
                raise RuntimeError('自动解压尚未完成，请先恢复插件配置')
        listing = {}
        for f in fetch_savepath_files(adapter, leg.savepath):
            name = f['file_name']
            if name in listing and (name in names or name in self.state['files']):
                raise RuntimeError(f'资源盘存在多个同名文件，暂不下载：{name}')
            listing[name] = f.get('size')
        for name, size in intent.get('sizes', {}).items():
            if name in listing and listing[name] != size:
                raise RuntimeError(f'资源盘同名文件大小与转存计划不符，暂不下载：{name}')
        if self.goal and not aggregate_sync.has_batch(self.state['files'], listing):
            raise RuntimeError('资源盘前序文件缺失或大小变化，暂不下载')
        return {name: listing[name] for name in names if name in listing}

    def _confirm(self, found):
        intent = self.state.pop('intent')
        self.state['files'].update(found)
        if self.goal:
            self.goal['next'] += len(intent['names'])
            if self.goal['next'] > self.goal['last']:
                self.state.pop('transfer_goal', None)
                self.goal = None

    def collected(self, leg, adapter):
        intent = self.state['intent']
        found = self._resource_files(leg, adapter, intent)
        if not found or (not intent.get('unarchive') and len(found) != len(intent['names'])):
            raise RuntimeError('保存目录尚未确认全部转存文件，本次不触发后续同步')
        self._confirm(found)
        aggregate_sync.checkpoint(self.db, self.task, self.state)
        self.selected = leg.shareurl

    def reconcile(self):
        intent = self.state.get('intent')
        if not intent:
            return
        if intent['drive'] == '115':
            # Only an interrupted legacy batch can contain a primary transfer.
            files = json.loads(aggregate_sync.primary_snapshot(self.db, self.task, self._primary_adapter()).files_json)
            self.state['primary'].extend(f['file_name'] for f in files if f['file_name'] in intent['names'])
        else:
            leg = self.resource_task()
            payload = {'account_name': leg.account_name, 'shareurl': leg.shareurl}
            self.manager.init_for_tasks([payload])
            adapter = self.manager.get_adapter_for_task(payload)
            if not adapter or adapter.DRIVE_TYPE != intent['drive'] or adapter.account_name != leg.account_name:
                raise RuntimeError('恢复时无法确认原网盘账号')
            found = self._resource_files(leg, adapter, intent)
            if self.goal:
                if found and (intent.get('unarchive') or len(found) == len(intent['names'])):
                    self._confirm(found)
                else:
                    # A partial receipt is not a contiguous prefix. Replan from the last confirmed batch.
                    self.state.pop('intent')
                return
            self.state['files'].update(found)
        self.state.pop('intent')


def run_aggregate(executor, task, log, manager, defer_plugins, keep_runtime_tree, progress):
    db = executor.db
    state = aggregate_sync.claim(db, task)
    status, message = 'success', '本次无新增，无需同步'
    queue = False
    batch = None
    execution = None
    if state is None:
        paused = json.loads(task.extra_json).get('aggregate_sync_paused')
        status, message = 'skipped', '聚合同步已暂停，跳过本次转存' if paused else '上次聚合任务尚未结束，跳过本次执行'
    else:
        try:
            if state['stage'] == 'transfer':
                manager = manager or DatabaseAccountManager(db)
                batch = _Batch(db, task, state, log, manager, progress)
                batch.reconcile()
                if batch.goal or (not state['files'] and not state['primary']):
                    result = executor.run_task(batch.resource_task(), log=log, persist_execution=False, account_manager=manager,
                                               defer_plugins=defer_plugins, keep_runtime_tree=keep_runtime_tree, progress=progress)
                    if result.status != 'success':
                        status, message = result.status, result.message
                if batch.selected and auto_update_enabled(batch.extra):
                    task.shareurl = batch.selected
                if state.get('intent') or state.get('transfer_goal'):
                    raise RuntimeError(message if status != 'success' else '转存计划未完成，暂不下载')
                if state['files']:
                    log.line(f"资源盘已确认全部 {len(state['files'])} 个文件，统一提交同步")
                    state['stage'] = 'download'
                elif state['primary']:
                    state['stage'] = 'library'
            queue = state['stage'] != 'transfer'
            if queue:
                state['queued'] = True
                log.line('已安排后台同步：' + {'download': '下载 → 上传 → 入库', 'upload': '上传 → 入库', 'library': '入库'}[state['stage']])
                if status == 'success':
                    execution = start_sync_history(db, task.id, state, log=log,
                                                   tree_summary=str(batch.tree) if batch else None)
                aggregate_sync.checkpoint(db, task, state)
            elif status == 'success':
                aggregate_sync.finish_batch(db, task)
            else:
                aggregate_sync.checkpoint(db, task, None)
        except Exception as exc:
            db.rollback()
            execution = None
            state.pop('queued', None)
            state.pop('drama_execution_id', None)
            status, message = 'failed', str(exc) or type(exc).__name__
            state.update(status='failed', message='等待下次执行核对转存结果' if state['stage'] == 'transfer' else '后台同步未能启动，请重试')
            aggregate_sync.checkpoint(db, task, state)
            queue = False
    if execution is None:
        log.line(message)
        execution = TaskExecution(task_id=task.id, status=status, message=message, stage='aggregate',
                                  started_at=log.started_at, finished_at=datetime.now(), run_log=log.render(),
                                  tree_summary=str(batch.tree) if batch else None, adapter_snapshot='{}', plugins_snapshot='[]')
        db.add(execution)
        db.commit()
    execution._aggregate = True
    execution._aggregate_submitted = queue and status == 'success'
    execution._tmdb_skips = log.tmdb_skips
    execution._tv_skips = log.tv_skips
    execution._suspect_folders = log.suspect_folders
    execution._has_new_files = bool(batch and batch.tree._transfer_count)
    if keep_runtime_tree and batch:
        execution._runtime_tree = batch.tree
        execution._runtime_adapter = batch.primary_adapter
        execution._runtime_task_data = task_to_dict(task)
    if queue:
        # A failed transfer may still have files to sync; the parent already owns that alert.
        if not aggregate_sync.submit(task.id, state['attempt_id'], notify_failure=status != 'failed', progress=progress):
            db.expire_all()
    return execution
