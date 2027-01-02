"""Cloud189 adapter configuration, transfers and task tracking."""

import json
import re
import time
from typing import Any, Dict, List

from .account import set_config_saver as set_config_saver
from .client import (
    Cloud189CaptchaRequired as Cloud189CaptchaRequired,
    Cloud189SecondValidRequired as Cloud189SecondValidRequired,
)
from .files import Cloud189Files
from .shares import Cloud189Shares


class Cloud189Adapter(Cloud189Files, Cloud189Shares):
    DRIVE_TYPE = "cloud189"
    DRIVE_NAME = "天翼云盘"
    CONFIG_FORMAT = "kv"
    default_config = {
        "username": "",
        "password": "",
        "ssoncookie": "",
        "protocol": "pc",
        "name": "",
        "debug": False,
    }
    config_fields = [
        {
            "key": "username",
            "label": "用户名",
            "description": "天翼云盘登录用户名。",
            "input_type": "text",
            "required": False,
            "secret": False,
            "placeholder": "",
        },
        {
            "key": "password",
            "label": "密码",
            "description": "天翼云盘登录密码；如已填写 ssoncookie 可留空。",
            "input_type": "password",
            "required": False,
            "secret": True,
            "placeholder": "",
        },
        {
            "key": "ssoncookie",
            "label": "SSO Cookie",
            "description": "已获取到的登录态；支持 ssoncookie 或 SSON。",
            "input_type": "textarea",
            "required": False,
            "secret": True,
            "placeholder": "ssoncookie",
        },
        {
            "key": "protocol",
            "label": "协议",
            "description": "请求协议，默认 pc。",
            "input_type": "text",
            "required": False,
            "secret": False,
            "placeholder": "pc",
        },
        {
            "key": "name",
            "label": "账户别名",
            "description": "可选，用于区分多个天翼云盘账户。",
            "input_type": "text",
            "required": False,
            "secret": False,
            "placeholder": "",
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

    def _create_batch_task(self, task_type: str, task_infos: List[Dict[str, Any]], target_folder_id: str, share_id: str = "") -> str:
        self._ensure_login()
        url = f"{self.HOST_URL}/createBatchTask.action"
        data: Dict[str, Any] = {"type": task_type, "taskInfos": json.dumps(task_infos, ensure_ascii=False)}
        if target_folder_id:
            data["targetFolderId"] = str(target_folder_id)
        if share_id:
            data["shareId"] = str(share_id)
        resp = self._request("POST", url, data=data, timeout=15)
        task_id = (resp.text or "").strip().strip('"').strip("'")
        try:
            j = json.loads(task_id)
        except Exception:
            j = None
        if isinstance(j, dict) and "taskId" in j:
            task_id = j["taskId"]
        if not task_id:
            raise RuntimeError("创建任务失败")
        return task_id

    def _check_batch_task(self, task_type: str, task_id: str) -> Dict[str, Any]:
        self._ensure_login()
        url = f"{self.HOST_URL}/checkBatchTask.action"
        j = self._request_json("POST", url, data={"type": task_type, "taskId": task_id}, timeout=15)
        if not isinstance(j, dict):
            raise RuntimeError("查询任务失败")
        return j

    def save_file(
        self,
        fid_list: List[str],
        fid_token_list: List[str],
        to_pdir_fid: str,
        pwd_id: str,
        stoken: str,
        file_names: List[str] = None,
    ) -> Dict:
        try:
            self._ensure_login()
            if not fid_list:
                return {"code": 0, "message": "success", "data": {"task_id": ""}}
            access_code = ""
            st_share_id = ""
            st_share_mode = ""
            st_root_file_id = ""
            try:
                st = json.loads(stoken) if stoken and stoken.strip().startswith("{") else {}
                if isinstance(st, dict):
                    access_code = str(st.get("accessCode") or "")
                    st_share_id = str(st.get("shareId") or "")
                    st_share_mode = str(st.get("shareMode") or "")
                    st_root_file_id = str(st.get("rootFileId") or "")
            except Exception:
                access_code = ""
            if not access_code:
                access_code = (stoken or "").strip()

            share_id = ""
            share_mode = "3"
            root_file_id = ""
            if st_share_id:
                share_id = st_share_id
            if st_share_mode:
                share_mode = st_share_mode
            if st_root_file_id:
                root_file_id = st_root_file_id

            meta2 = None
            if not share_mode or not root_file_id:
                meta2 = self._get_share_info_by_code_v2(pwd_id)
                if meta2:
                    share_mode = str(meta2.get("shareMode") or share_mode or "3")
                    root_file_id = str(meta2.get("fileId") or root_file_id or "")
                    if not share_id:
                        share_id = str(meta2.get("shareId") or "")

            if share_mode == "1" and access_code and not share_id:
                checked = self._check_access_code(pwd_id, access_code)
                if checked:
                    share_id = checked
            if not share_id:
                html = self._fetch_share_page(pwd_id)
                meta = self._parse_share_page(html)
                share_id = meta.get("shareId") or ""
            if not share_id:
                return {"code": 1, "message": "解析分享失败", "data": {}}

            if root_file_id:
                try:
                    _ = self._list_share_dir_by_code_v2({"shareId": share_id, "shareMode": share_mode}, root_file_id, access_code)
                except Exception as e:
                    return {"code": 1, "message": str(e) or "解析分享失败", "data": {}}
            target = self._map_root_fid(to_pdir_fid)

            before_items: Dict[str, str] = {}
            if file_names:
                try:
                    before_dir = self.ls_dir(target, max_items=1000)
                    if isinstance(before_dir, dict) and before_dir.get("code") == 0:
                        for it in before_dir.get("data", {}).get("list", []) or []:
                            if not isinstance(it, dict):
                                continue
                            fid0 = str(it.get("fid") or "")
                            name0 = str(it.get("file_name") or "")
                            if fid0:
                                before_items[fid0] = name0
                except Exception:
                    before_items = {}

            task_infos: List[Dict[str, Any]] = []
            for i, fid in enumerate(fid_list):
                token = (fid_token_list[i] if fid_token_list and i < len(fid_token_list) else "") or ""
                pid = "0"
                is_folder = 0
                name = ""
                if token:
                    try:
                        t = json.loads(token)
                        if isinstance(t, dict):
                            pid = str(t.get("pid", "0"))
                            is_folder = 1 if int(t.get("dir", 0) or 0) else 0
                            name = str(t.get("name") or "")
                    except Exception:
                        pid = "0"
                task_infos.append(
                    {
                        "fileId": str(fid),
                        "srcParentId": str(pid),
                        "fileName": name,
                        "isFolder": int(is_folder),
                    }
                )
            task_id = self._create_batch_task("SHARE_SAVE", task_infos, target, share_id=share_id)

            if not file_names:
                return {"code": 0, "message": "success", "data": {"task_id": task_id}}

            def _clean_name(s: str) -> str:
                try:
                    return re.sub(r"[^\w\s\.]", "", str(s or ""))
                except Exception:
                    return str(s or "")

            name_to_fids: Dict[str, List[str]] = {}
            deadline = time.time() + 120
            while time.time() < deadline:
                try:
                    after_dir = self.ls_dir(target, max_items=1000)
                    if not isinstance(after_dir, dict) or after_dir.get("code") != 0:
                        time.sleep(1)
                        continue
                    items = after_dir.get("data", {}).get("list", []) or []
                    for it in items:
                        if not isinstance(it, dict):
                            continue
                        fid0 = str(it.get("fid") or "")
                        name0 = str(it.get("file_name") or "")
                        if not fid0 or fid0 in before_items:
                            continue
                        if not name0:
                            continue
                        name_to_fids.setdefault(name0, [])
                        if fid0 not in name_to_fids[name0]:
                            name_to_fids[name0].append(fid0)
                    total_new = sum(len(v) for v in name_to_fids.values())
                    if total_new >= len(file_names):
                        break
                except Exception:
                    pass
                time.sleep(2)

            aligned: List[str] = []
            used: set = set()
            for fname in file_names:
                fid0 = ""
                lst = name_to_fids.get(fname) or []
                for cand in lst:
                    if cand and cand not in used:
                        fid0 = cand
                        break
                if not fid0:
                    fname_clean = _clean_name(fname)
                    for k, lst2 in name_to_fids.items():
                        if _clean_name(k) != fname_clean:
                            continue
                        for cand in lst2:
                            if cand and cand not in used:
                                fid0 = cand
                                break
                        if fid0:
                            break
                if fid0:
                    used.add(fid0)
                aligned.append(fid0)

            return {
                "code": 0,
                "message": "success",
                "data": {"task_id": task_id, "save_as_top_fids": aligned, "_sync": True},
            }
        except Exception as e:
            return {"code": 1, "message": str(e), "data": {}}

    def query_task(self, task_id: str) -> Dict:
        try:
            self._ensure_login()
            if not task_id:
                return {"code": 0, "message": "ok", "data": {"save_as": {"save_as_top_fids": []}}}
            tries = 0
            last_status = None
            last_j: Any = None

            def _snip_obj(obj: Any, n: int = 600) -> str:
                try:
                    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
                except Exception:
                    s = str(obj)
                s = (s or "").replace("\r", " ").replace("\n", " ").strip()
                return s[:n]

            while True:
                j = self._check_batch_task("SHARE_SAVE", task_id)
                if isinstance(j, dict) and (j.get("success") is False):
                    err = str(j.get("errorMsg") or j.get("error_msg") or j.get("res_message") or "任务失败")
                    code = str(j.get("errorCode") or j.get("error_code") or "").strip()
                    if code.lower() == "invalidargument" or "无法识别的任务" in err:
                        try:
                            j = self._open_batch_check_task("SHARE_SAVE", task_id)
                        except Exception:
                            raise RuntimeError(err)
                    else:
                        raise RuntimeError(err)
                status = j.get("taskStatus")
                last_status = status
                last_j = j
                if status in (4, "4"):
                    break
                if status in (5, "5", -1, "-1"):
                    raise RuntimeError(f"任务失败 status={status} detail={_snip_obj(j)}")
                tries += 1
                if tries > 200:
                    raise RuntimeError(f"任务超时 status={last_status} detail={_snip_obj(last_j)}")
                time.sleep(0.5)
            ids = j.get("successedFileIdList") or j.get("successedFileIdList".lower()) or []
            if not isinstance(ids, list):
                ids = []
            save_as_top_fids = [str(x) for x in ids if str(x)]
            return {"code": 0, "message": "ok", "data": {"save_as": {"save_as_top_fids": save_as_top_fids}}}
        except Exception as e:
            return {"code": 1, "message": str(e), "data": {"save_as": {"save_as_top_fids": []}}}
