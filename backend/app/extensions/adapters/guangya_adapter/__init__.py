"""Guangya adapter configuration, transfers and task tracking."""
from __future__ import annotations

import time
from typing import Any, Dict, List

from .client import (
    generate_did as generate_did,
    generate_traceparent as generate_traceparent,
    GuangyaClientLite as GuangyaClientLite,
)
from .files import GuangyaFiles
from .responses import _deep_get, _extract_message, _extract_data, _clean_text
from .shares import GuangyaShares


class GuangyaAdapter(GuangyaFiles, GuangyaShares):
    DRIVE_TYPE = "guangya"
    DRIVE_NAME = "光鸭云盘"
    CONFIG_FORMAT = "kv"
    default_config = {
        "phone_number": "",
        "access_token": "",
        "refresh_token": "",
        "device_id": "",
    }
    config_fields = [
        {
            "key": "phone_number",
            "label": "手机号",
            "description": "用于短信登录，格式如 +86 13800138000。",
            "input_type": "text",
            "required": False,
            "secret": False,
            "placeholder": "+86 13800138000",
        },
        {
            "key": "access_token",
            "label": "Access Token",
            "description": "已有登录态时可直接填写；若过期会尝试结合 refresh_token 自动刷新。",
            "input_type": "textarea",
            "required": False,
            "secret": True,
            "placeholder": "access_token",
        },
        {
            "key": "refresh_token",
            "label": "Refresh Token",
            "description": "建议与 access_token 一起填写；短信登录成功后也会自动更新。",
            "input_type": "textarea",
            "required": False,
            "secret": True,
            "placeholder": "refresh_token",
        },
        {
            "key": "device_id",
            "label": "Device ID",
            "description": "可选；不填则自动生成并持久化。",
            "input_type": "text",
            "required": False,
            "secret": False,
            "placeholder": "自动生成",
        },
    ]

    def _diff_dest_dir(self, dest_fid: str, before_fids: set[str], file_names: list[str]) -> list[str]:
        dest_payload = self.ls_dir(dest_fid, max_items=1000)
        if dest_payload.get("code") != 0:
            return []
        items = (dest_payload.get("data") or {}).get("list") or []
        name_to_fids: dict[str, list[str]] = {}
        for item in items:
            if not isinstance(item, dict):
                continue
            fid = _clean_text(item.get("fid"))
            name = _clean_text(item.get("file_name"))
            if not fid or fid in before_fids or not name:
                continue
            name_to_fids.setdefault(name, []).append(fid)
        aligned: list[str] = []
        used: set[str] = set()
        for name in file_names:
            target = ""
            for fid in name_to_fids.get(name, []):
                if fid not in used:
                    target = fid
                    break
            if target:
                used.add(target)
            aligned.append(target)
        return aligned

    def _task_is_done(self, payload: dict[str, Any]) -> bool:
        status = _deep_get(_extract_data(payload), "status", "taskStatus", "state") or _deep_get(payload, "status", "taskStatus", "state")
        status_text = str(status or "").strip().lower()
        if status_text in {"2", "3", "4", "done", "success", "completed", "finish", "finished"}:
            return True
        message = _extract_message(payload).lower()
        return any(token in message for token in ("完成", "成功", "finished", "success"))

    def _task_is_failed(self, payload: dict[str, Any]) -> bool:
        status = _deep_get(_extract_data(payload), "status", "taskStatus", "state") or _deep_get(payload, "status", "taskStatus", "state")
        status_text = str(status or "").strip().lower()
        if status_text in {"5", "-1", "failed", "error"}:
            return True
        message = _extract_message(payload).lower()
        return any(token in message for token in ("失败", "error", "failed"))

    def save_file(
        self,
        fid_list: List[str],
        fid_token_list: List[str],
        to_pdir_fid: str,
        pwd_id: str,
        stoken: str,
        file_names: List[str] | None = None,
    ) -> Dict:
        try:
            self._ensure_login()
            cleaned_fids = [_clean_text(fid) for fid in fid_list if _clean_text(fid)]
            if not cleaned_fids:
                return {
                    "code": 0,
                    "message": "success",
                    "data": {"task_id": f"guangya_sync_{int(time.time())}", "save_as_top_fids": [], "_sync": True},
                }
            token_payload = self._parse_stoken(stoken, pwd_id)
            access_token = _clean_text(token_payload.get("access_token"))
            if not access_token:
                return {"code": 1, "message": "分享访问令牌获取失败", "data": {}}
            dest_fid = self._normalize_output_fid(to_pdir_fid)
            before_fids: set[str] = set()
            if file_names:
                before_payload = self.ls_dir(dest_fid, max_items=1000)
                if before_payload.get("code") == 0:
                    for item in ((before_payload.get("data") or {}).get("list") or []):
                        if isinstance(item, dict) and _clean_text(item.get("fid")):
                            before_fids.add(_clean_text(item.get("fid")))
            payload = self._client.share_restore(access_token, cleaned_fids, parent_id="" if dest_fid == "0" else dest_fid)
            self._raise_if_failed(payload, "转存失败")
            task_id = self._extract_task_id(payload)
            if task_id:
                for _ in range(20):
                    status_payload = self._client.get_task_status(task_id)
                    if self._task_is_failed(status_payload):
                        raise RuntimeError(_extract_message(status_payload, "转存任务失败"))
                    if self._task_is_done(status_payload):
                        break
                    time.sleep(1)
            aligned: list[str] = []
            if file_names:
                for _ in range(15):
                    aligned = self._diff_dest_dir(dest_fid, before_fids, file_names)
                    if aligned and any(aligned):
                        break
                    time.sleep(1)
            return {
                "code": 0,
                "message": "success",
                "data": {
                    "task_id": task_id or f"guangya_sync_{int(time.time())}",
                    "save_as_top_fids": aligned,
                    "_sync": True,
                },
            }
        except Exception as exc:
            return {"code": 1, "message": str(exc), "data": {}}

    def query_task(self, task_id: str) -> Dict:
        try:
            if not _clean_text(task_id) or _clean_text(task_id).startswith("guangya_sync_"):
                return {"code": 0, "message": "ok", "data": {"status": 2, "save_as": {"save_as_top_fids": []}}}
            self._ensure_login()
            payload = self._client.get_task_status(_clean_text(task_id))
            if self._task_is_failed(payload):
                return {"code": 1, "message": _extract_message(payload, "转存任务失败"), "data": {"save_as": {"save_as_top_fids": []}}}
            status = 2 if self._task_is_done(payload) else 1
            return {"code": 0, "message": "ok", "data": {"status": status, "save_as": {"save_as_top_fids": []}}}
        except Exception as exc:
            return {"code": 1, "message": str(exc), "data": {"save_as": {"save_as_top_fids": []}}}
