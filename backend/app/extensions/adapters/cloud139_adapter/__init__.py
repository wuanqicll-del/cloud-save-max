"""Cloud139 adapter configuration, transfers and task tracking."""
from __future__ import annotations

import json
import time
from typing import Dict, List

from .files import Cloud139Files
from .shares import Cloud139Shares


class Cloud139Adapter(Cloud139Files, Cloud139Shares):
    DRIVE_TYPE = "cloud139"
    DRIVE_NAME = "移动云盘"
    CONFIG_FORMAT = "kv"
    default_config = {
        "authorization": "",
        "cookie": "",
        "phone": "",
        "debug": False,
    }
    config_fields = [
        {
            "key": "authorization",
            "label": "Authorization",
            "description": "抓包获得的 Basic Authorization，支持带或不带 Basic 前缀。",
            "input_type": "textarea",
            "required": False,
            "secret": True,
            "placeholder": "Basic xxxxx",
        },
        {
            "key": "cookie",
            "label": "Cookie",
            "description": "浏览器 Cookie 字符串；未填写 Authorization 时可作为备用登录态。",
            "input_type": "textarea",
            "required": False,
            "secret": True,
            "placeholder": "sid=...",
        },
        {
            "key": "phone",
            "label": "手机号",
            "description": "请求体里的账号信息，若 Authorization 内可解析出手机号可留空。",
            "input_type": "text",
            "required": False,
            "secret": False,
            "placeholder": "13800138000",
        },
        {
            "key": "debug",
            "label": "调试模式",
            "description": "开启后输出更多调试日志。",
            "input_type": "switch",
            "required": False,
            "secret": False,
            "placeholder": "",
        },
    ]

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
            if not fid_list:
                return {"code": 0, "message": "success", "data": {"task_id": "", "save_as_top_fids": [], "_sync": True}}

            token = self._parse_share_token(stoken)
            passwd = str(token.get("passwd") or "")
            co_path_list: list[str] = []
            ca_path_list: list[str] = []
            for idx, fid in enumerate(fid_list):
                fid_token = str(fid_token_list[idx] or "") if idx < len(fid_token_list or []) else ""
                try:
                    payload = json.loads(fid_token) if fid_token else {}
                except Exception:
                    payload = {}
                path = str(payload.get("path") or fid or "").strip()
                if not path:
                    continue
                if int(payload.get("dir") or 0):
                    ca_path_list.append(path)
                else:
                    co_path_list.append(path)
            need_password = bool(passwd)
            target_catalog_id = "/" if str(to_pdir_fid or "") in ("", "0", "/", "root") else str(to_pdir_fid)
            data = self._share_kd_post(
                "/yun-share/richlifeApp/devapp/IBatchOprTask/createOuterLinkBatchOprTask",
                {
                    "createOuterLinkBatchOprTaskReq": {
                        "msisdn": self._phone or "",
                        "ownerAccount": "",
                        "taskType": 1,
                        "linkID": str(pwd_id),
                        "needPassword": need_password,
                        "taskInfo": {
                            "linkID": str(pwd_id),
                            "needPassword": need_password,
                            "contentInfoList": co_path_list,
                            "catalogInfoList": ca_path_list,
                            "newCatalogID": target_catalog_id,
                        },
                    }
                },
            )
            task_id = str((data or {}).get("taskID") or (data or {}).get("taskId") or "")

            before_names: set[str] = set()
            if file_names:
                before = self.ls_dir(target_catalog_id, max_items=1000)
                for item in (((before or {}).get("data") or {}).get("list") or []):
                    name = str(item.get("file_name") or "")
                    if name:
                        before_names.add(name)

            aligned_fids: list[str] = []
            if file_names:
                deadline = time.time() + 60
                while time.time() < deadline:
                    listing = self.ls_dir(target_catalog_id, max_items=1000)
                    if (listing or {}).get("code") != 0:
                        time.sleep(1.5)
                        continue
                    new_map: dict[str, str] = {}
                    for item in (((listing or {}).get("data") or {}).get("list") or []):
                        fid = str(item.get("fid") or "")
                        name = str(item.get("file_name") or "")
                        if not fid or not name or name in before_names:
                            continue
                        if name not in new_map:
                            new_map[name] = fid
                    aligned_fids = [new_map.get(str(name or ""), "") for name in file_names]
                    if any(aligned_fids):
                        break
                    time.sleep(1.5)

            return {
                "code": 0,
                "message": "success",
                "data": {
                    "task_id": task_id,
                    "save_as_top_fids": [x for x in aligned_fids if x],
                    "_sync": True,
                },
            }
        except Exception as exc:
            return {"code": 1, "message": str(exc), "data": {}}

    def query_task(self, task_id: str) -> Dict:
        if not str(task_id or "").strip():
            return {"code": 0, "message": "ok", "data": {"status": 2, "save_as": {"save_as_top_fids": []}}}
        try:
            payload = self._personal_kd_post("/hcy/task/get", {"taskId": str(task_id)}, "/")
        except Exception:
            payload = {}
        status = str((payload or {}).get("status") or (payload or {}).get("taskStatus") or "2")
        if status in ("success", "2"):
            normalized_status: int | str = 2
        elif status in ("failed", "3"):
            normalized_status = 3
        else:
            normalized_status = status or 1
        return {
            "code": 0 if normalized_status != 3 else 1,
            "message": "ok" if normalized_status != 3 else str((payload or {}).get("message") or "任务失败"),
            "data": {
                "status": normalized_status,
                "save_as": {"save_as_top_fids": []},
            },
        }
