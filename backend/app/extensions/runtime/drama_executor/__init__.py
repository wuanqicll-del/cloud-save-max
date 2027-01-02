from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from typing import Any

from treelib import Tree

from app.extensions.runtime.execution_log import ExecutionLog
from app.services.drama.activity import mark_transferring
from app.services.drama.filters import ShareDirectoryCache, ShareFilters, beijing_file_date
from app.services.drives.items import (
    is_dir as _is_dir,
    item_fid as _get_fid,
    item_fid_token,
    item_name as _get_name,
    item_size,
    source_item,
)
from app.services.drama.episodes import EpisodePlanner, Selection
from app.services.drama.progress import AiredProgress
from .transfer import DramaPlanItem, DriveTransfer


class SkipTask(Exception):
    pass


class DramaTaskExecutor:
    def __init__(self, *, adapter: Any, task_data: dict[str, Any], log: ExecutionLog | None = None, share_cache=None,
                 progress: AiredProgress | None = None):
        self.adapter = adapter
        self.drive = DriveTransfer(adapter, log)
        self.progress = progress or AiredProgress()
        self.share_cache = share_cache or ShareDirectoryCache()
        self.filters = ShareFilters(task_data.get('addition') or {})
        self.task_data = task_data
        self.log = log
        self.transfer_count = 0
        self.source_days: dict[str, str] = {}

    def _share_groups(self, pwd_id: str, stoken: str, pdir_fid: str, passcode=''):
        def read(fid: str, full: bool):
            detail = self.drive.read_share('get_detail', lambda: self.adapter.get_detail(
                pwd_id, stoken, fid, fetch_share_full_path=int(full)), 'list')
            return detail['data'] if detail else None

        read = self.share_cache.reader(self.adapter, pwd_id, passcode, read, log=self.drive.line)
        return self.filters.collect(read, pdir_fid, log=self.drive.line)

    def _collect_current(self, planner, preferred):
        url = str(self.task_data.get('shareurl') or '').strip()
        if not url:
            self.drive.line('未填写分享链接，按所选网盘自动搜索')
            return
        self.drive.set_stage('share_parse')
        pwd_id, passcode, start_fid, _ = self.adapter.extract_url(url)
        if not pwd_id:
            self.drive.line('无法解析当前分享链接')
            return
        self.drive.set_stage('get_stoken')
        token = self.drive.read_share('get_stoken', lambda: self.adapter.get_stoken(pwd_id, passcode or ''), 'stoken')
        if not token:
            return
        data = token['data']
        author = data.get('author') or {}
        name = (author.get('nick_name') or author.get('nickname') or author.get('user_name') or author.get('name')
                or '') if isinstance(author, dict) else ''
        self.drive.set_stage('fetch_share_items')
        groups = self._share_groups(str(pwd_id), str(data['stoken']), str(start_fid or ''), passcode)
        self.drive.line(f'当前分享筛选后目录数：{len(groups)}')
        author_name = str(name).strip()
        planner.add(url, groups, preferred=author_name in preferred, author=author_name)

    def _build_plan(self, db, task, batch, dest_files):
        from app.services.drama.autoupdate import collect_alternatives, is_auto_update_task, preferred_authors

        goal = batch.goal if batch else None
        current = season = None
        if batch:
            current = int(getattr(batch.snapshot, 'saved_latest_episode', None) or 0)
            season = batch.season or getattr(batch.snapshot, 'saved_latest_season', None)
            if goal:
                current, season = goal['next'] - 1, goal['season']
                self.drive.line(f"续接未完成的转存计划：E{current + 1}–E{goal['last']}")
        known = [_get_name(row) for row in (batch.primary_files if batch else dest_files) if not _is_dir(row)]
        planner = EpisodePlanner(db, self.task_data, self.filters, known=known, current=current, season=season,
                                 accepts_season=batch.accepts_season if batch else None,
                                 aired=(self.progress.season, self.progress.episode), log=self.log,
                                 skips=self.log.tmdb_skips if self.log else None)
        automatic = task is not None and is_auto_update_task(db, task)
        preferred = preferred_authors(db, task) if automatic else set()
        if self.filters.levels:
            self.drive.line('文件大小档位：' + '、'.join(reversed(self.filters.levels.values())))
        self._collect_current(planner, preferred)
        search_error = None
        if automatic:
            self.drive.set_stage('shareurl_search')
            search_error = collect_alternatives(
                db, task, planner, progress=self.progress, addition=self.task_data.get('addition') or {},
                preferred=preferred, share_cache=self.share_cache, log=self.drive.line)
        self.drive.set_stage('plan_transfer')
        choices = planner.finish(last=goal['last'] if goal else None, log=self.drive.line)
        if search_error and not choices:
            self.drive.set_stage('shareurl_search')
            raise RuntimeError(search_error)
        if batch:
            batch.set_goal(choices)
        if not choices:
            self.drive.line('没有符合筛选、去重和连贯性要求的文件')
        elif self.filters.levels and planner.consecutive:
            counts = Counter(f['_tier'] for choice in choices for f in choice.files)
            self.drive.line('择档结果：' + '，'.join(f'{self.filters.tier_label(t)} {counts[t]} 集'
                                             for t in sorted(counts, reverse=True)))
        return choices

    def _prepare_transfer(self, choice: Selection, pwd_id: str, stoken: str, staged: dict) -> list[DramaPlanItem]:
        # Only the chosen directory is read again, using the same share session as save_file.
        pending = {f['fid'] for f in choice.files if f['file_name_re'] not in staged}
        fresh = {}
        if pending:
            self.drive.set_stage('refresh_share_files')
            self.drive.line(f'转存前实时刷新选中目录，核对 {len(pending)} 个文件')
            detail = self.drive.read_share('get_detail', lambda: self.adapter.get_detail(
                pwd_id, stoken, choice.fid, fetch_share_full_path=0), 'list')
            if detail is None:
                raise RuntimeError('无法刷新选中的分享目录，已停止本批转存')
            for raw in detail['data']['list']:
                if not isinstance(raw, dict) or _is_dir(raw):
                    continue
                fid = _get_fid(raw)
                if fid in pending:
                    if fid in fresh:
                        raise RuntimeError('刷新后出现重复文件标识，已停止本批转存')
                    fresh[fid] = raw

        plan = []
        for item in choice.files:
            fid, name, target = item['fid'], item['file_name'], item['file_name_re']
            token = None
            current = item
            if target not in staged:
                raw = fresh.get(fid)
                if raw is None:
                    raise RuntimeError(f'刷新后找不到原文件，已停止本批转存：{name}')
                current = source_item(raw)
                if (current['file_name'] != name or current['size'] != item['size'] or self.filters.file_flag(current)):
                    raise RuntimeError(f'文件已变化或不再符合筛选条件，已停止本批转存：{name}')
                token = item_fid_token(raw)
                if not token or not token.strip():
                    raise RuntimeError(f'刷新后缺少文件转存凭据，已停止本批转存：{name}')
            plan.append(DramaPlanItem(fid, token, name, target, beijing_file_date(current.get('updated_at')), current.get('size')))
        if pending:
            self.drive.line(f'实时核对通过：{len(pending)} 个文件')
        return plan

    def _validate_schedule(self):
        extra = self.task_data.get("extra") or {}
        allow_once = bool(extra.get("allow_once"))
        runweek_mode = str(extra.get("runweek_mode") or "manual").strip().lower()
        runweek = extra.get("runweek") or []
        now = datetime.now()
        self.drive.set_stage("validate_schedule")
        self.drive.section("验证调度条件")
        self.drive.line(f"执行时间: {now.strftime('%Y-%m-%d %H:%M:%S')}")
        if allow_once:
            self.drive.line("运行一次: 忽略按星期运行限制")
        elif runweek_mode == "auto":
            tmdb_id = int(self.task_data.get("tmdb_id") or 0)
            tmdb_media_type = str(self.task_data.get("tmdb_media_type") or "").strip().lower()
            if tmdb_id <= 0 or tmdb_media_type != "tv":
                self.drive.line("跳过: 自动识别运行星期需要绑定 TMDB TV")
                raise SkipTask("未绑定 TMDB TV")
            if not bool(self.task_data.get("tmdb_configured")):
                self.drive.line("跳过: TMDB 未配置，无法自动识别运行星期")
                raise SkipTask("TMDB 未配置")
            days = self.task_data.get("tmdb_episode_weekdays") or self.task_data.get("tmdb_update_weekdays") or []
            try:
                week = set(int(x) for x in (days or []))
            except Exception:
                week = set()
            week = {int(x) for x in week if 1 <= int(x) <= 7}
            if not week:
                self.drive.line("跳过: 无法自动识别运行星期")
                raise SkipTask("无法自动识别运行星期")
            if now.isoweekday() not in week:
                self.drive.line(f"跳过: 星期 {now.isoweekday()} 不在 {sorted(list(week))}")
                raise SkipTask("不在允许运行的星期范围内")
        else:
            if not runweek:
                self.drive.line("未配置运行星期: 默认允许运行")
            else:
                try:
                    week = set(int(x) for x in runweek)
                except Exception:
                    week = set()
                week = {int(x) for x in week if 1 <= int(x) <= 7}
                if not week:
                    self.drive.line("跳过: 未配置运行星期")
                    raise SkipTask("未配置运行星期")
                if now.isoweekday() not in week:
                    self.drive.line(f"跳过: 星期 {now.isoweekday()} 不在 {sorted(list(week))}")
                    raise SkipTask("不在允许运行的星期范围内")

    def execute(self, *, db=None, task=None, tree=None) -> Tree:
        self._validate_schedule()
        batch = self.task_data.get('_aggregate_batch')
        if batch:
            batch.refresh_initial()
        if tree is None:
            tree = Tree()
            tree.create_node(str(self.task_data.get('taskname') or ''), 'root')
        tree._transfer_count = 0

        savepath = str(self.task_data.get("savepath") or "").rstrip("/")
        self.drive.set_stage("ensure_dest_dir")
        self.drive.section("准备保存目录")
        self.drive.line(f"保存路径: {savepath}")
        dest_root_fid = self.drive.find_directory(savepath)
        dest_file_list = []
        if dest_root_fid:
            dest_file_list = (self.drive.list_directory(dest_root_fid).get('data') or {}).get('list') or []
        staged = {}
        if batch:
            for row in dest_file_list:
                name = _get_name(row)
                staged[name] = None if _is_dir(row) or name in staged else item_size(row)
        if batch and batch.goal:
            from app.services.aggregate.sync import has_batch
            if not has_batch(batch.state['files'], staged):
                raise RuntimeError('资源盘已确认的文件缺失或大小变化，保留断点，暂不下载')
        self.drive.section('收集资源并生成转存计划')
        choices = self._build_plan(db, task, batch, dest_file_list)
        if staged:
            for choice in choices:
                for item in choice.files:
                    name = item['file_name_re']
                    if name in staged and ((item.get('size') or 0) <= 0 or item['size'] != staged[name]):
                        raise RuntimeError(f'资源盘同名文件大小不符或无法确认，已停止转存：{name}')
        if not choices:
            tree.create_node('无可转存文件', 'empty', parent='root')
            self.drive.set_stage('end')
            return tree
        if not dest_root_fid:
            self.drive.set_stage('ensure_dest_dir')
            dest_root_fid = self.drive.ensure_directory(savepath)
        self.drive.line(f"目标目录 fid: {dest_root_fid}")
        try:
            normalized_savepath = re.sub(r"/{2,}", "/", f"/{savepath}")
            if not hasattr(self.adapter, "savepath_fid") or not isinstance(getattr(self.adapter, "savepath_fid"), dict):
                setattr(self.adapter, "savepath_fid", {"/": "0"})
            self.adapter.savepath_fid[normalized_savepath] = str(dest_root_fid)
            if str(savepath).strip() and savepath != normalized_savepath:
                self.adapter.savepath_fid[str(savepath)] = str(dest_root_fid)
        except Exception:
            pass
        sources = {}
        for number, choice in enumerate(choices, 1):
            self.drive.section(f'执行转存 {number}/{len(choices)}')
            source = sources.setdefault(choice.url, len(sources) + 1)
            first, last = choice.files[0]['_episode'][1], choice.files[-1]['_episode'][1]
            span = f'E{first}–E{last}' if first and last else f'{len(choice.files)} 个文件'
            self.drive.line(f'资源 {source}，选中分享目录：{choice.fid or "根目录"}，{span}')
            pwd_id = stoken = ''
            if any(f['file_name_re'] not in staged for f in choice.files):
                self.drive.set_stage('get_stoken')
                pwd_id, passcode, _, _ = self.adapter.extract_url(choice.url)
                if not pwd_id:
                    raise RuntimeError('无法解析选中的分享链接，已停止本批转存')
                token = self.drive.read_share('get_stoken', lambda: self.adapter.get_stoken(pwd_id, passcode or ''), 'stoken')
                if not token:
                    raise RuntimeError('无法获取选中的分享凭据，已停止本批转存')
                stoken = token['data']['stoken']
            plan = self._prepare_transfer(choice, str(pwd_id), str(stoken), staged)
            if batch:
                batch.record_plan(plan)
                plan = [item for item in plan if item.target_name not in staged]
            self.drive.line(f'待转存文件数: {len(plan)}')
            if plan:
                mark_transferring(self.task_data.get('task_uid'))
                self.drive.set_stage('save_file')
                saved_fids = self.drive.save_files(pwd_id=str(pwd_id), stoken=str(stoken),
                                                       dest_root_fid=dest_root_fid, plan=plan)
                self.drive.set_stage('rename')
                saved_fids = self.drive.rename_files(saved_fids=saved_fids, plan=plan, dest_root_fid=dest_root_fid)
                for item, saved_fid in zip(plan, saved_fids):
                    self.transfer_count += 1
                    if not batch:
                        self.source_days[item.target_name.strip()] = item.source_day
                    data = dict(fid=saved_fid, file_name=item.origin_name, file_name_re=item.target_name, is_dir=False)
                    tag = f'{self.transfer_count}. {item.origin_name} -> {item.target_name}'
                    tree.create_node(tag, f'item-{self.transfer_count}', parent='root', data=data)
                tree._transfer_count = self.transfer_count
            if task is not None and choice.url != str(task.shareurl or '').strip():
                task.shareurl = self.task_data['shareurl'] = choice.url
                self.drive.line('已采用新分享链接，保留原始目录范围')
            if batch:
                batch.collected(task, self.adapter)

        if tree.size() <= 1:
            tree.create_node("无可转存文件", "empty", parent="root")
            self.drive.line("无可转存文件")
        self.drive.set_stage("end")
        return tree
