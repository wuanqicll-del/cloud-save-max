from __future__ import annotations

import inspect
import logging
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, TypeVar

from treelib import Tree

from app.core.settings import settings
from app.extensions.runtime.execution_log import ExecutionLog
from app.extensions.runtime.retry_utils import RetryResult, is_transient_error, retry_call, summarize_payload
from app.services.drama_filters import (
    ShareDirectoryCache, ShareFilters, beijing_file_date, is_dir as _is_dir, item_fid as _get_fid, item_name as _get_name, source_item,
)
from app.services.drama_share_consecutive import EpisodePlanner, Selection
from app.services.drama_update_progress import AiredProgress


logger = logging.getLogger(__name__)



class SkipTask(Exception):
    pass


T = TypeVar("T")


def _validate_code_status(action: str, resp: Any) -> RetryResult:
    if not isinstance(resp, dict):
        return RetryResult(value=resp, ok=True)
    status = resp.get("status")
    if status is not None and status not in (200, "200"):
        return RetryResult(
            value=resp,
            ok=False,
            error_message=f"{action} status={status} message={resp.get('message') or ''} resp={summarize_payload(resp)}",
        )
    code = resp.get("code")
    if code is not None and code not in (0, "0"):
        return RetryResult(
            value=resp,
            ok=False,
            error_message=f"{action} code={code} message={resp.get('message') or ''} resp={summarize_payload(resp)}",
        )
    return RetryResult(value=resp, ok=True)


def _normalize_name(name: str, ignore_extension: bool) -> str:
    normalized = name.strip().lower()
    if not ignore_extension:
        return normalized
    if "." in normalized:
        return normalized.rsplit(".", 1)[0]
    return normalized


def _get_fid_token(payload: dict[str, Any]) -> str | None:
    value = payload.get("fid_token") or payload.get("share_fid_token") or payload.get("token")
    if value is None:
        return None
    return str(value)


@dataclass(slots=True)
class DramaPlanItem:
    fid: str
    fid_token: str | None
    origin_name: str
    target_name: str
    source_day: str


class DramaTaskExecutor:
    def __init__(self, *, adapter: Any, task_data: dict[str, Any], log: ExecutionLog | None = None, share_cache=None,
                 progress: AiredProgress | None = None):
        self.adapter = adapter
        self.progress = progress or AiredProgress()
        self.share_cache = share_cache or ShareDirectoryCache()
        self.filters = ShareFilters(task_data.get('addition') or {})
        self.task_data = task_data
        self.log = log
        self.transfer_count = 0
        self.source_days: dict[str, str] = {}

    def _set_stage(self, stage: str | None) -> None:
        if self.log:
            self.log.set_stage(stage)

    def _section(self, title: str) -> None:
        if self.log:
            self.log.section(title)

    def _line(self, text: str = "") -> None:
        if self.log:
            self.log.line(text)

    def _retry(
        self,
        *,
        action: str,
        fn: Callable[[], T],
        validate: Callable[[T], RetryResult] | None = None,
    ) -> T:
        return retry_call(
            action=action,
            fn=fn,
            validate=validate,
            attempts=int(getattr(settings, "drama_runtime_retry_max_attempts", 3) or 3),
            backoff_seconds=float(getattr(settings, "drama_runtime_retry_backoff_seconds", 1.0) or 1.0),
            max_backoff_seconds=float(getattr(settings, "drama_runtime_retry_max_backoff_seconds", 8.0) or 8.0),
            jitter_ratio=float(getattr(settings, "drama_runtime_retry_jitter_ratio", 0.2) or 0.2),
            emit=self._line,
            log=logger,
        )

    def _ls_dir(self, pdir_fid: str) -> dict[str, Any]:
        return self._retry(
            action="ls_dir",
            fn=lambda: self.adapter.ls_dir(pdir_fid, max_items=0) or {},
            validate=lambda r: _validate_code_status("ls_dir", r),
        )

    def _mkdir(self, savepath: str) -> dict[str, Any]:
        return self._retry(
            action="mkdir",
            fn=lambda: self.adapter.mkdir(savepath),
            validate=lambda r: _validate_code_status("mkdir", r),
        )

    def _query_task(self, job_id: str) -> dict[str, Any]:
        return self._retry(
            action="query_task",
            fn=lambda: self.adapter.query_task(str(job_id)) or {},
            validate=lambda r: _validate_code_status("query_task", r),
        )

    def _try_get_dir_fid(self, dir_path: str) -> str | None:
        fids = self._retry(action="get_fids", fn=lambda: self.adapter.get_fids([dir_path]) or [])
        for item in fids:
            if (item.get("file_path") or item.get("path")) == dir_path and item.get("fid"):
                return str(item["fid"])
        if fids and fids[0].get("fid"):
            return str(fids[0]["fid"])
        return None

    def _ensure_dest_dir_fid(self, savepath: str) -> str:
        existing = self._try_get_dir_fid(savepath)
        if existing:
            return existing
        response = self._mkdir(savepath)
        if not response:
            raise RuntimeError("创建目录失败")
        created = self._try_get_dir_fid(savepath)
        if created:
            return created
        raise RuntimeError("创建目录失败")

    def _list_dest_names(self, dest_fid: str, ignore_extension: bool) -> set[str]:
        listing = self._ls_dir(dest_fid)
        raw_items = (((listing or {}).get("data") or {}).get("list")) or []
        names: set[str] = set()
        for raw in raw_items:
            if _is_dir(raw):
                continue
            name = _get_name(raw)
            if not name:
                continue
            names.add(_normalize_name(name, ignore_extension))
        return names

    def _read_share(self, action: str, fn: Callable[[], dict], field: str) -> dict | None:
        def read():
            response = fn()
            if not isinstance(response, dict):
                raise RuntimeError(f"{action} invalid response")
            if _validate_code_status(action, response).ok:
                data = response.get('data')
                value = data.get(field) if isinstance(data, dict) else None
                valid = isinstance(value, list) if field == 'list' else bool(value)
                if not valid:
                    raise RuntimeError(f"{action} missing {field}")
                return response

            # Preserve the original failure payload for retry and notification.
            message = str(response.get('message') or response.get('error') or '')
            codes = (str(response.get('status')), str(response.get('code')))
            if (is_transient_error(payload=response)
                    or any(re.fullmatch(r'401|407|408|425|429|5\d\d', code) for code in codes)
                    or re.search(r'登录|cookie|unauthenticated|unauthorized|access[_ ]?token|账[号户](?:已)?(?:异常|失效|冻结|认证失败)'
                                 r'|网络错误|请求失败|限流|请求过于频繁|connectionerror|network error|name resolution', message, re.I)):
                return response
            self._line(f"当前分享没有可转存的文件：{message or action}")
            return None

        return self._retry(action=action, fn=read, validate=lambda r: _validate_code_status(action, r))

    def _share_groups(self, pwd_id: str, stoken: str, pdir_fid: str, passcode=''):
        def read(fid: str, full: bool):
            detail = self._read_share('get_detail', lambda: self.adapter.get_detail(
                pwd_id, stoken, fid, fetch_share_full_path=int(full)), 'list')
            return detail['data'] if detail else None

        read = self.share_cache.reader(self.adapter, pwd_id, passcode, read, log=self._line)
        return self.filters.collect(read, pdir_fid, log=self._line)

    def _list_dest_dir_map(self, dest_fid: str) -> dict[str, str]:
        listing = self._ls_dir(dest_fid)
        raw_items = (((listing or {}).get("data") or {}).get("list")) or []
        result: dict[str, str] = {}
        for raw in raw_items:
            if not _is_dir(raw):
                continue
            name = _get_name(raw)
            fid = _get_fid(raw)
            if name and fid:
                result[name] = fid
        return result

    def _call_save_file(
        self,
        *,
        fid_list: list[str],
        fid_token_list: list[str],
        to_pdir_fid: str,
        pwd_id: str,
        stoken: str,
        file_names: list[str],
    ) -> dict[str, Any]:
        params = inspect.signature(self.adapter.save_file).parameters
        accepts_names = 'file_names' in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        options = {'file_names': file_names} if accepts_names else {}
        return self.adapter.save_file(fid_list, fid_token_list, to_pdir_fid, pwd_id, stoken, **options)

    def _extract_saved_fids(
        self,
        *,
        save_file_return: dict[str, Any] | None,
        query_task_return: dict[str, Any] | None,
    ) -> tuple[list[str], str]:
        data = (save_file_return or {}).get("data") or {}
        if data.get("_sync") and data.get("save_as_top_fids") is not None:
            fids = [str(x).strip() for x in (data.get("save_as_top_fids") or []) if str(x).strip()]
            return fids, "save_file.data.save_as_top_fids"

        drive_type = str(getattr(self.adapter, "DRIVE_TYPE", "") or "")
        qdata = (query_task_return or {}).get("data") or {}
        save_as = (qdata.get("save_as") or {}) if isinstance(qdata, dict) else {}
        if drive_type == "uc":
            if save_as.get("save_as_select_top_fids") is not None:
                fids = [str(x).strip() for x in (save_as.get("save_as_select_top_fids") or []) if str(x).strip()]
                return fids, "query_task.data.save_as.save_as_select_top_fids"
        if save_as.get("save_as_top_fids") is not None:
            fids = [str(x).strip() for x in (save_as.get("save_as_top_fids") or []) if str(x).strip()]
            return fids, "query_task.data.save_as.save_as_top_fids"
        return [], "missing"

    def _save_with_saved_fids(self, *, pwd_id: str, stoken: str, dest_root_fid: str, plan: list[DramaPlanItem]) -> list[str]:
        fid_list = [item.fid for item in plan]
        fid_token_list = [item.fid_token or "" for item in plan]
        file_names = [item.origin_name for item in plan]
        if any(not token for token in fid_token_list):
            raise RuntimeError("分享列表缺少 fid_token，无法转存")

        drive_type = str(getattr(self.adapter, "DRIVE_TYPE", "") or "")
        actual_save_fid = str(dest_root_fid)
        share_folder_fid = None
        if drive_type == "uc" and hasattr(self.adapter, "get_or_create_share_folder") and hasattr(self.adapter, "move_files_to_target"):
            share_folder_fid = self.adapter.get_or_create_share_folder()
            if share_folder_fid:
                actual_save_fid = str(share_folder_fid)
                self._line("使用中转目录: 来自：分享")
            else:
                self._line("获取中转目录失败，直接转存到目标目录")

        saved_fids: list[str] = []
        err_msg: str | None = None
        idx = 0
        while idx < len(fid_list):
            batch_fids = fid_list[idx : idx + 100]
            batch_tokens = fid_token_list[idx : idx + 100]
            batch_names = file_names[idx : idx + 100]
            idx += 100

            save_ret = self._call_save_file(
                fid_list=batch_fids,
                fid_token_list=batch_tokens,
                to_pdir_fid=actual_save_fid,
                pwd_id=str(pwd_id),
                stoken=str(stoken),
                file_names=batch_names,
            ) or {}
            if (save_ret.get("code") not in (0, "0", None)) or (save_ret.get("status") not in (200, "200", None)):
                err_msg = str(save_ret.get("message") or "转存失败")
                break

            qret = None
            job_id = (
                (save_ret.get("data") or {}).get("task_id")
                or (save_ret.get("data") or {}).get("taskId")
                or save_ret.get("task_id")
                or save_ret.get("taskId")
                or ""
            ).strip()
            if job_id:
                self._line(f"转存任务 id: {job_id}")
                qret = self._query_task(str(job_id))
                status = ((qret.get("data") or {}).get("status"))
                if status not in (2, "2", None):
                    err_msg = str((qret.get("data") or {}).get("message") or qret.get("message") or "转存任务失败")
                    break

            batch_saved, source = self._extract_saved_fids(save_file_return=save_ret, query_task_return=qret)
            self._line(f"saved_fids: {len(batch_saved)}（来源={source}）")
            if len(batch_saved) != len(batch_fids) or len(set(batch_saved)) != len(batch_fids):
                raise RuntimeError('网盘未完整确认本批转存结果，已停止后续批次')
            saved_fids.extend(batch_saved)

        if err_msg:
            raise RuntimeError(err_msg)
        if not saved_fids:
            raise RuntimeError("转存任务完成但未返回转存后 fid 列表")

        if share_folder_fid and drive_type == "uc":
            self._set_stage("move_files")
            self._section("移动到目标目录")
            self._line(f"移动文件数: {len(saved_fids)}")
            move_ret = self.adapter.move_files_to_target(saved_fids, str(dest_root_fid)) or {}
            if move_ret.get("code") not in (0, "0", None):
                raise RuntimeError(str(move_ret.get("message") or "移动失败"))

        return saved_fids

    def _collect_current(self, planner, preferred):
        url = str(self.task_data.get('shareurl') or '').strip()
        if not url:
            self._line('未填写分享链接，按所选网盘自动搜索')
            return
        self._set_stage('share_parse')
        pwd_id, passcode, start_fid, _ = self.adapter.extract_url(url)
        if not pwd_id:
            self._line('无法解析当前分享链接')
            return
        self._set_stage('get_stoken')
        token = self._read_share('get_stoken', lambda: self.adapter.get_stoken(pwd_id, passcode or ''), 'stoken')
        if not token:
            return
        data = token['data']
        author = data.get('author') or {}
        name = (author.get('nick_name') or author.get('nickname') or author.get('user_name') or author.get('name')
                or '') if isinstance(author, dict) else ''
        self._set_stage('fetch_share_items')
        groups = self._share_groups(str(pwd_id), str(data['stoken']), str(start_fid or ''), passcode)
        self._line(f'当前分享筛选后目录数：{len(groups)}')
        author_name = str(name).strip()
        planner.add(url, groups, preferred=author_name in preferred, author=author_name)

    def _build_plan(self, db, task, batch, dest_files):
        from app.services.drama_share_autoupdate import collect_alternatives, is_auto_update_task, preferred_authors

        goal = batch.goal if batch else None
        current = season = None
        if batch:
            current = int(getattr(batch.snapshot, 'saved_latest_episode', None) or 0)
            season = batch.season or getattr(batch.snapshot, 'saved_latest_season', None)
            if goal:
                current, season = goal['next'] - 1, goal['season']
                self._line(f"续接未完成的转存计划：E{current + 1}–E{goal['last']}")
        known = [_get_name(row) for row in (batch.primary_files if batch else dest_files) if not _is_dir(row)]
        planner = EpisodePlanner(db, self.task_data, self.filters, known=known, current=current, season=season,
                                 accepts_season=batch.accepts_season if batch else None,
                                 aired=(self.progress.season, self.progress.episode), log=self.log,
                                 skips=self.log.tmdb_skips if self.log else None)
        automatic = task is not None and is_auto_update_task(db, task)
        preferred = preferred_authors(db, task) if automatic else set()
        if self.filters.levels:
            self._line('文件大小档位：' + '、'.join(reversed(self.filters.levels.values())))
        self._collect_current(planner, preferred)
        if automatic:
            self._set_stage('shareurl_search')
            collect_alternatives(db, task, planner, progress=self.progress, addition=self.task_data.get('addition') or {},
                                 preferred=preferred, share_cache=self.share_cache, log=self._line)
        self._set_stage('plan_transfer')
        choices = planner.finish(last=goal['last'] if goal else None, log=self._line)
        if batch:
            batch.set_goal(choices)
        if not choices:
            self._line('没有符合筛选、去重和连贯性要求的文件')
        elif self.filters.levels and planner.consecutive:
            counts = Counter(f['_tier'] for choice in choices for f in choice.files)
            self._line('择档结果：' + '，'.join(f'{self.filters.tier_label(t)} {counts[t]} 集'
                                             for t in sorted(counts, reverse=True)))
        return choices

    def _prepare_transfer(self, choice: Selection, pwd_id: str, stoken: str, staged: set[str]) -> list[DramaPlanItem]:
        # Only the chosen directory is read again, using the same share session as save_file.
        pending = {f['fid'] for f in choice.files if f['file_name_re'] not in staged}
        fresh = {}
        if pending:
            self._set_stage('refresh_share_files')
            self._line(f'转存前实时刷新选中目录，核对 {len(pending)} 个文件')
            detail = self._read_share('get_detail', lambda: self.adapter.get_detail(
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
                token = _get_fid_token(raw)
                if not token or not token.strip():
                    raise RuntimeError(f'刷新后缺少文件转存凭据，已停止本批转存：{name}')
            plan.append(DramaPlanItem(fid, token, name, target, beijing_file_date(current.get('updated_at'))))
        if pending:
            self._line(f'实时核对通过：{len(pending)} 个文件')
        return plan

    def _rename_one(self, *, fid: str, origin: str, target: str) -> bool:
        fid = str(fid or "").strip()
        origin = str(origin or "")
        target = str(target or "")
        if not fid or not origin or not target or origin == target:
            return True
        try:
            self._retry(
                action="rename",
                fn=lambda: self.adapter.rename(fid, target),
                validate=lambda r: _validate_code_status("rename", r),
            )
            return True
        except Exception as exc:
            self._line(f"FAIL: 重命名失败 {origin} → {target} err={str(exc).strip() or type(exc).__name__}")
            return False

    def _rename_by_fids(self, *, saved_fids: list[str], plan: list[DramaPlanItem], dest_root_fid: str) -> None:
        dest_root_fid = str(dest_root_fid or "").strip()
        attempted: list[tuple[str, str, str]] = []
        failed: set[str] = set()

        limit = min(len(saved_fids), len(plan))
        for i in range(limit):
            fid = str(saved_fids[i] or "").strip()
            if not fid:
                continue
            origin = str(plan[i].origin_name or "")
            target = str(plan[i].target_name or "")
            if not origin or not target or origin == target:
                continue
            attempted.append((fid, origin, target))
            self._line(f"重命名：{origin} → {target}")
            if not self._rename_one(fid=fid, origin=origin, target=target):
                failed.add(fid)

        if not attempted or not dest_root_fid:
            return

        fid_name: dict[str, str] = {}
        try:
            listing = self._ls_dir(dest_root_fid)
            items = (((listing or {}).get("data") or {}).get("list")) or []
            for raw in items:
                if _is_dir(raw):
                    continue
                fid = str(_get_fid(raw) or "").strip()
                if not fid:
                    continue
                fid_name[fid] = str(_get_name(raw) or "")
        except Exception as exc:
            self._line(f"INFO: 重命名校验失败，无法读取目标目录 err={str(exc).strip() or type(exc).__name__}")
            fid_name = {}

        need_retry: list[tuple[str, str, str]] = []
        for fid, origin, target in attempted:
            current = fid_name.get(fid)
            if current == target:
                continue
            need_retry.append((fid, origin, target))

        retry_success = 0
        retry_failed = 0
        if need_retry:
            self._line(f"二次校验：待重试 {len(need_retry)}/{len(attempted)}")
            for fid, origin, target in need_retry:
                self._line(f"重试重命名：{origin} → {target}")
                if self._rename_one(fid=fid, origin=origin, target=target):
                    retry_success += 1
                else:
                    retry_failed += 1

        final_ok = 0
        final_failed = 0
        try:
            listing = self._ls_dir(dest_root_fid)
            items = (((listing or {}).get("data") or {}).get("list")) or []
            fid_name = {}
            for raw in items:
                if _is_dir(raw):
                    continue
                fid = str(_get_fid(raw) or "").strip()
                if not fid:
                    continue
                fid_name[fid] = str(_get_name(raw) or "")
            for fid, _origin, target in attempted:
                if fid_name.get(fid) == target:
                    final_ok += 1
                else:
                    final_failed += 1
        except Exception:
            final_ok = len(attempted) - len(failed)
            final_failed = len(failed)

        self._line(
            f"重命名摘要: total={len(attempted)} ok={final_ok} failed={final_failed} retry_ok={retry_success} retry_failed={retry_failed}"
        )
        if final_failed:
            raise RuntimeError('重命名未全部成功，已停止后续批次')

    def execute(self, *, db=None, task=None, tree=None) -> Tree:
        extra = self.task_data.get("extra") or {}
        allow_once = bool(extra.get("allow_once"))
        runweek_mode = str(extra.get("runweek_mode") or "manual").strip().lower()
        runweek = extra.get("runweek") or []
        now = datetime.now()
        self._set_stage("validate_schedule")
        self._section("验证调度条件")
        self._line(f"执行时间: {now.strftime('%Y-%m-%d %H:%M:%S')}")
        if allow_once:
            self._line("运行一次: 忽略按星期运行限制")
        elif runweek_mode == "auto":
            tmdb_id = int(self.task_data.get("tmdb_id") or 0)
            tmdb_media_type = str(self.task_data.get("tmdb_media_type") or "").strip().lower()
            if tmdb_id <= 0 or tmdb_media_type != "tv":
                self._line("跳过: 自动识别运行星期需要绑定 TMDB TV")
                raise SkipTask("未绑定 TMDB TV")
            if not bool(self.task_data.get("tmdb_configured")):
                self._line("跳过: TMDB 未配置，无法自动识别运行星期")
                raise SkipTask("TMDB 未配置")
            days = self.task_data.get("tmdb_episode_weekdays") or self.task_data.get("tmdb_update_weekdays") or []
            try:
                week = set(int(x) for x in (days or []))
            except Exception:
                week = set()
            week = {int(x) for x in week if 1 <= int(x) <= 7}
            if not week:
                self._line("跳过: 无法自动识别运行星期")
                raise SkipTask("无法自动识别运行星期")
            if now.isoweekday() not in week:
                self._line(f"跳过: 星期 {now.isoweekday()} 不在 {sorted(list(week))}")
                raise SkipTask("不在允许运行的星期范围内")
        else:
            if not runweek:
                self._line("未配置运行星期: 默认允许运行")
            else:
                try:
                    week = set(int(x) for x in runweek)
                except Exception:
                    week = set()
                week = {int(x) for x in week if 1 <= int(x) <= 7}
                if not week:
                    self._line("跳过: 未配置运行星期")
                    raise SkipTask("未配置运行星期")
                if now.isoweekday() not in week:
                    self._line(f"跳过: 星期 {now.isoweekday()} 不在 {sorted(list(week))}")
                    raise SkipTask("不在允许运行的星期范围内")

        batch = self.task_data.get('_aggregate_batch')
        if batch:
            batch.refresh_initial()
        if tree is None:
            tree = Tree()
            tree.create_node(str(self.task_data.get('taskname') or ''), 'root')
        tree._transfer_count = 0

        savepath = str(self.task_data.get("savepath") or "").rstrip("/")
        self._set_stage("ensure_dest_dir")
        self._section("准备保存目录")
        self._line(f"保存路径: {savepath}")
        dest_root_fid = self._try_get_dir_fid(savepath)
        dest_file_list = []
        if dest_root_fid:
            dest_file_list = (self._ls_dir(dest_root_fid).get('data') or {}).get('list') or []
        staged = {_get_name(row): source_item(row)['size'] for row in dest_file_list if not _is_dir(row)} if batch else {}
        if batch and batch.goal:
            from app.services.aggregate_sync import _has_batch
            if not _has_batch(batch.state['files'], staged):
                raise RuntimeError('资源盘已确认的文件缺失或大小变化，保留断点，暂不下载')
        self._section('收集资源并生成转存计划')
        choices = self._build_plan(db, task, batch, dest_file_list)
        if not choices:
            tree.create_node('无可转存文件', 'empty', parent='root')
            self._set_stage('end')
            return tree
        if not dest_root_fid:
            self._set_stage('ensure_dest_dir')
            dest_root_fid = self._ensure_dest_dir_fid(savepath)
        self._line(f"目标目录 fid: {dest_root_fid}")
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
            self._section(f'执行转存 {number}/{len(choices)}')
            source = sources.setdefault(choice.url, len(sources) + 1)
            first, last = choice.files[0]['_episode'][1], choice.files[-1]['_episode'][1]
            span = f'E{first}–E{last}' if first and last else f'{len(choice.files)} 个文件'
            self._line(f'资源 {source}，选中分享目录：{choice.fid or "根目录"}，{span}')
            pwd_id = stoken = ''
            if any(f['file_name_re'] not in staged for f in choice.files):
                self._set_stage('get_stoken')
                pwd_id, passcode, _, _ = self.adapter.extract_url(choice.url)
                if not pwd_id:
                    raise RuntimeError('无法解析选中的分享链接，已停止本批转存')
                token = self._read_share('get_stoken', lambda: self.adapter.get_stoken(pwd_id, passcode or ''), 'stoken')
                if not token:
                    raise RuntimeError('无法获取选中的分享凭据，已停止本批转存')
                stoken = token['data']['stoken']
            plan = self._prepare_transfer(choice, str(pwd_id), str(stoken), set(staged))
            if batch:
                batch.record_plan(plan)
                plan = [item for item in plan if item.target_name not in staged]
            self._line(f'待转存文件数: {len(plan)}')
            if plan:
                self._set_stage('save_file')
                saved_fids = self._save_with_saved_fids(pwd_id=str(pwd_id), stoken=str(stoken),
                                                       dest_root_fid=dest_root_fid, plan=plan)
                self._set_stage('rename')
                self._rename_by_fids(saved_fids=saved_fids, plan=plan, dest_root_fid=dest_root_fid)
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
                self._line('已采用新分享链接，保留原始目录范围')
            if batch:
                batch.collected(task, self.adapter)

        if tree.size() <= 1:
            tree.create_node("无可转存文件", "empty", parent="root")
            self._line("无可转存文件")
        self._set_stage("end")
        return tree
