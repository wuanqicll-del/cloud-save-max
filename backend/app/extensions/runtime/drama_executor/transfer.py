from __future__ import annotations

import inspect
import logging
import re
import time
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Callable, TypeVar

from app.core.settings import settings
from app.extensions.runtime.retry_utils import RetryResult, is_transient_error, retry_call, summarize_payload
from app.services.drives.items import is_dir as _is_dir, item_fid as _get_fid, item_name as _get_name, item_size


logger = logging.getLogger(__name__)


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


@dataclass(slots=True)
class DramaPlanItem:
    fid: str
    fid_token: str | None
    origin_name: str
    target_name: str
    source_day: str
    size: int | None = None


class DriveTransfer:
    def __init__(self, adapter, log):
        self.adapter = adapter
        self.log = log

    def set_stage(self, stage: str | None) -> None:
        if self.log:
            self.log.set_stage(stage)

    def section(self, title: str) -> None:
        if self.log:
            self.log.section(title)

    def line(self, text: str = "") -> None:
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
            # A Baidu rename invalidates its path identifier; verify before replaying it.
            attempts=1 if action == "rename" and getattr(self.adapter, "DRIVE_TYPE", "") == "baidu"
            else int(getattr(settings, "drama_runtime_retry_max_attempts", 3) or 3),
            backoff_seconds=float(getattr(settings, "drama_runtime_retry_backoff_seconds", 1.0) or 1.0),
            max_backoff_seconds=float(getattr(settings, "drama_runtime_retry_max_backoff_seconds", 8.0) or 8.0),
            jitter_ratio=float(getattr(settings, "drama_runtime_retry_jitter_ratio", 0.2) or 0.2),
            emit=self.line,
            log=logger,
        )

    def list_directory(self, pdir_fid: str) -> dict[str, Any]:
        options = {'strict': True} if getattr(self.adapter, 'DRIVE_TYPE', None) == '115' else {}
        return self._retry(
            action="ls_dir",
            fn=lambda: self.adapter.ls_dir(pdir_fid, max_items=0, **options) or {},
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

    def find_directory(self, dir_path: str) -> str | None:
        if getattr(self.adapter, 'DRIVE_TYPE', None) == '115':
            from app.services.drama.snapshots import resolve_dir_fid

            return resolve_dir_fid(self.adapter, dir_path)
        fids = self._retry(action="get_fids", fn=lambda: self.adapter.get_fids([dir_path]) or [])
        for item in fids:
            if (item.get("file_path") or item.get("path")) == dir_path and item.get("fid"):
                return str(item["fid"])
        if fids and fids[0].get("fid"):
            return str(fids[0]["fid"])
        return None

    def ensure_directory(self, savepath: str) -> str:
        existing = self.find_directory(savepath)
        if existing:
            return existing
        response = self._mkdir(savepath)
        if not response:
            raise RuntimeError("创建目录失败")
        created = self.find_directory(savepath)
        if created:
            return created
        raise RuntimeError("创建目录失败")

    def read_share(self, action: str, fn: Callable[[], dict], field: str) -> dict | None:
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
            self.line(f"当前分享没有可转存的文件：{message or action}")
            return None

        return self._retry(action=action, fn=read, validate=lambda r: _validate_code_status(action, r))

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

    def save_files(self, *, pwd_id: str, stoken: str, dest_root_fid: str, plan: list[DramaPlanItem]) -> list[str]:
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
                self.line("使用中转目录: 来自：分享")
            else:
                self.line("获取中转目录失败，直接转存到目标目录")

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
                self.line(f"转存任务 id: {job_id}")
                qret = self._query_task(str(job_id))
                status = ((qret.get("data") or {}).get("status"))
                if status not in (2, "2", None):
                    err_msg = str((qret.get("data") or {}).get("message") or qret.get("message") or "转存任务失败")
                    break

            batch_saved, source = self._extract_saved_fids(save_file_return=save_ret, query_task_return=qret)
            self.line(f"saved_fids: {len(batch_saved)}（来源={source}）")
            if len(batch_saved) != len(batch_fids) or len(set(batch_saved)) != len(batch_fids):
                raise RuntimeError('网盘未完整确认本批转存结果，已停止后续批次')
            saved_fids.extend(batch_saved)

        if err_msg:
            raise RuntimeError(err_msg)
        if not saved_fids:
            raise RuntimeError("转存任务完成但未返回转存后 fid 列表")

        if share_folder_fid and drive_type == "uc":
            self.set_stage("move_files")
            self.section("移动到目标目录")
            self.line(f"移动文件数: {len(saved_fids)}")
            move_ret = self.adapter.move_files_to_target(saved_fids, str(dest_root_fid)) or {}
            if move_ret.get("code") not in (0, "0", None):
                raise RuntimeError(str(move_ret.get("message") or "移动失败"))

        return saved_fids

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
            self.line(f"FAIL: 重命名失败 {origin} → {target} err={str(exc).strip() or type(exc).__name__}")
            return False

    def _destination_entries(self, dest_fid: str) -> dict[str, dict]:
        listing = self.list_directory(dest_fid)
        items = ((listing or {}).get("data") or {}).get("list") or []
        return {fid: row for row in items if (fid := _get_fid(row).strip())}

    def _rename_state(self, entries, dest_fid, fid, origin, target, size):
        current = entries.get(fid)
        if getattr(self.adapter, "DRIVE_TYPE", "") != "baidu":
            return "done" if current and not _is_dir(current) and _get_name(current) == target else "retry"

        # Only an unchanged source and a vacant destination permit another move.
        root = PurePosixPath(dest_fid)
        if not size or size <= 0:
            return "unknown"
        renamed = entries.get(str(root / target))
        if (current and not renamed and not _is_dir(current)
                and _get_name(current) == origin and item_size(current) == size):
            return "retry"
        if (not current and renamed and not _is_dir(renamed)
                and _get_name(renamed) == target and item_size(renamed) == size):
            return "done"
        return "unknown"

    def rename_files(self, *, saved_fids: list[str], plan: list[DramaPlanItem], dest_root_fid: str) -> list[str]:
        dest_root_fid = str(dest_root_fid or "").strip()
        baidu = getattr(self.adapter, 'DRIVE_TYPE', '') == 'baidu'
        attempted: list[tuple[str, str, str, int | None]] = []
        failed: set[str] = set()

        for raw_fid, entry in zip(saved_fids, plan):
            fid = str(raw_fid or "").strip()
            if not fid:
                continue
            origin = str(entry.origin_name or "")
            target = str(entry.target_name or "")
            if not origin or not target or origin == target:
                continue
            if baidu:
                path = PurePosixPath(fid)
                if (not path.is_absolute() or path.parent != PurePosixPath(dest_root_fid)
                        or PurePosixPath(target).name != target or target in ('.', '..')):
                    raise RuntimeError('百度改名路径与保存目录不符，已停止重命名')
                if path.name != origin:
                    from app.extensions.adapters.baidu_adapter import saved_name_key

                    if not saved_name_key(origin) or saved_name_key(origin) != saved_name_key(path.name):
                        raise RuntimeError('百度转存后的文件名与原文件不符，已停止重命名')
                    origin = path.name
                    if origin == target:
                        continue
            attempted.append((fid, origin, target, entry.size))

        for fid, origin, target, _ in attempted:
            self.line(f"重命名：{origin} → {target}")
            if not self._rename_one(fid=fid, origin=origin, target=target):
                failed.add(fid)

        if not attempted or not dest_root_fid:
            return saved_fids

        try:
            entries = self._destination_entries(dest_root_fid)
        except Exception as exc:
            self.line(f"INFO: 重命名校验失败，无法读取目标目录 err={str(exc).strip() or type(exc).__name__}")
            entries = {}

        def states(rows):
            return [self._rename_state(rows, dest_root_fid, *item) for item in attempted]

        initial = states(entries)
        need_retry = [item for item, state in zip(attempted, initial) if state == 'retry']
        if baidu and any(state != 'done' for state in initial):
            # Two independent listings must agree before a path can be reused.
            time.sleep(1)
            try:
                entries = self._destination_entries(dest_root_fid)
            except Exception as exc:
                raise RuntimeError('百度重命名结果未确认，请重新核对保存目录') from exc
            need_retry = [item for item in need_retry if self._rename_state(entries, dest_root_fid, *item) == 'retry']

        retry_success = 0
        retry_failed = 0
        if need_retry:
            self.line(f"二次校验：待重试 {len(need_retry)}/{len(attempted)}")
            for fid, origin, target, _ in need_retry:
                self.line(f"重试重命名：{origin} → {target}")
                if self._rename_one(fid=fid, origin=origin, target=target):
                    retry_success += 1
                else:
                    retry_failed += 1

        try:
            if baidu and need_retry:
                time.sleep(1)
            if not baidu or need_retry:
                entries = self._destination_entries(dest_root_fid)
            final_ok = states(entries).count('done')
        except Exception as exc:
            if baidu:
                raise RuntimeError("百度重命名结果未确认，请重新核对保存目录") from exc
            final_ok = len(attempted) - len(failed)
        final_failed = len(attempted) - final_ok

        self.line(
            f"重命名摘要: total={len(attempted)} ok={final_ok} failed={final_failed} retry_ok={retry_success} retry_failed={retry_failed}"
        )
        if final_failed:
            raise RuntimeError('重命名未全部成功，已停止后续批次')
        if baidu:
            renamed = {fid: str(PurePosixPath(dest_root_fid) / target) for fid, _, target, _ in attempted}
            return [renamed.get(fid, fid) for fid in saved_fids]
        return saved_fids
