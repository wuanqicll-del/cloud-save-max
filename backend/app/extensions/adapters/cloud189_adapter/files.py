"""Tianyi personal files, folder lookup and open batch operations."""

import json
import re
import time
from typing import Any, Dict, List, Optional

from .account import Cloud189Account


class Cloud189Files(Cloud189Account):
    def _map_root_fid(self, fid: str) -> str:
        if not fid or str(fid) in ("0", "root", "/"):
            return "-11"
        return str(fid)

    def ls_dir(self, pdir_fid: str, max_items: int = 0, **kwargs) -> Dict:
        try:
            self._ensure_login()
            fid = self._map_root_fid(pdir_fid)
            if str(fid) == "-11":
                url = f"{self.HOST_URL}/api/portal/listFiles.action"
                merged: List[Dict[str, Any]] = []
                page = 1
                while True:
                    j = self._request_json("GET", url, params={"fileId": "-11", "noCache": str(time.time())}, timeout=15)
                    if not isinstance(j, dict) or "errorCode" in j:
                        raise RuntimeError("获取目录列表失败")
                    data = j.get("data") or []
                    if not isinstance(data, list):
                        data = []
                    for it in data:
                        is_folder = bool(it.get("isFolder"))
                        merged.append(
                            {
                                "fid": str(it.get("fileId", "")),
                                "file_name": it.get("fileName", "") or "",
                                "dir": bool(is_folder),
                                "size": it.get("fileSize", 0) or 0,
                                "updated_at": self._parse_time_to_ts(it.get("lastOpTime") or it.get("createTime")),
                                "share_fid_token": "",
                            }
                        )
                    record_count = j.get("recordCount")
                    page_size = j.get("pageSize")
                    page_num = j.get("pageNum")
                    if isinstance(record_count, int) and isinstance(page_size, int) and isinstance(page_num, int):
                        if record_count <= page_size * page_num:
                            break
                    if not data:
                        break
                    page += 1
                    if page > 100:
                        break
                    time.sleep(0.2)
                if max_items > 0 and len(merged) > max_items:
                    merged = merged[:max_items]
                return {"code": 0, "message": "success", "data": {"list": merged}}

            url = f"{self.HOST_URL}/api/open/file/listFiles.action"
            merged: List[Dict[str, Any]] = []
            page = 1
            while True:
                params = {
                    "folderId": str(fid),
                    "orderBy": "lastOpTime",
                    "descending": "true",
                    "pageNum": page,
                    "pageSize": 60,
                    "iconOption": 5,
                    "mediaType": 0,
                    "noCache": str(time.time()),
                }
                j = self._request_json("GET", url, params=params, timeout=15)
                if not isinstance(j, dict) or "errorCode" in j:
                    raise RuntimeError("获取目录列表失败")
                ao = j.get("fileListAO") or {}
                folder_list = ao.get("folderList") or []
                file_list = ao.get("fileList") or []
                batch = []
                if isinstance(folder_list, list):
                    batch.extend(folder_list)
                if isinstance(file_list, list):
                    batch.extend(file_list)
                for it in batch:
                    is_folder = "fileCount" in it or bool(it.get("isFolder"))
                    merged.append(
                        {
                            "fid": str(it.get("id", "")),
                            "file_name": it.get("name", "") or "",
                            "dir": bool(is_folder),
                            "size": it.get("size", 0) or 0,
                            "updated_at": self._parse_time_to_ts(it.get("lastOpTime") or it.get("createDate")),
                            "share_fid_token": "",
                        }
                    )
                if max_items > 0 and len(merged) >= max_items:
                    merged = merged[:max_items]
                    break
                count = ao.get("count")
                page_size = 60
                if isinstance(count, int) and page * page_size >= count:
                    break
                if not batch:
                    break
                page += 1
                if page > 200:
                    break
                time.sleep(0.2)
            return {"code": 0, "message": "success", "data": {"list": merged}}
        except Exception as e:
            return {"code": 1, "message": str(e), "data": {"list": []}}

    def mkdir(self, dir_path: str) -> Dict:
        if not dir_path:
            return {"code": 1, "message": "目录不能为空", "data": {}}
        try:
            self._ensure_login()
        except Exception as e:
            return {"code": 1, "message": str(e), "data": {}}
        p = re.sub(r"/{2,}", "/", f"/{dir_path}".strip())
        if p == "/":
            return {"code": 0, "message": "success", "data": {"fid": "0"}}
        parts = [x for x in p.split("/") if x]
        parent_id = "-11"
        for name in parts:
            found = self._find_child_folder(parent_id, name)
            if found:
                parent_id = found
                continue
            url = f"{self.HOST_URL}/v2/createFolder.action"
            j = self._request_json("GET", url, params={"parentId": str(parent_id), "fileName": name}, timeout=15)
            fid = j.get("fileId") if isinstance(j, dict) else None
            if not fid:
                return {"code": 1, "message": "创建目录失败", "data": {}}
            parent_id = str(fid)
            time.sleep(0.1)
        return {"code": 0, "message": "success", "data": {"fid": str(parent_id)}}

    def _find_child_folder(self, parent_id: str, folder_name: str) -> str:
        try:
            self._ensure_login()
        except Exception:
            return ""
        url = f"{self.HOST_URL}/api/open/file/listFiles.action"
        page = 1
        while True:
            params = {
                "folderId": str(parent_id),
                "orderBy": "lastOpTime",
                "descending": "true",
                "pageNum": page,
                "pageSize": 60,
                "iconOption": 5,
                "mediaType": 0,
                "noCache": str(time.time()),
            }
            resp = self._session.get(url, params=params, timeout=15)
            if resp.status_code != 200:
                return ""
            try:
                j = resp.json()
            except Exception:
                return ""
            ao = j.get("fileListAO") or {}
            folder_list = ao.get("folderList") or []
            if isinstance(folder_list, list):
                for it in folder_list:
                    if (it.get("name") or "") == folder_name:
                        return str(it.get("id", ""))
            count = ao.get("count")
            if isinstance(count, int) and page * 60 >= count:
                break
            if not folder_list:
                break
            page += 1
            if page > 50:
                break
            time.sleep(0.1)
        return ""

    def rename(self, fid: str, file_name: str) -> Dict:
        try:
            self._ensure_login()
            url = f"{self.HOST_URL}/api/open/file/renameFile.action"
            new_name = str(file_name or "").replace("/", "_").strip()
            if not new_name:
                return {"code": 1, "message": "文件名不能为空", "data": {}}
            resp = self._session.post(
                url,
                data={"fileId": str(fid), "destFileName": new_name, "noCache": str(time.time())},
                headers={"Referer": "https://cloud.189.cn/", "Origin": "https://cloud.189.cn"},
                timeout=15,
            )
            resp.raise_for_status()
            j = resp.json()
            if isinstance(j, dict):
                if int(j.get("res_code", 1)) == 0:
                    return {"code": 0, "message": "success", "data": {}}
                if j.get("success") is True:
                    return {"code": 0, "message": "success", "data": {}}
                msg = j.get("res_message") or j.get("msg") or j.get("message") or ""
                return {"code": 1, "message": str(msg or "重命名失败"), "data": {}}
            return {"code": 1, "message": "重命名失败", "data": {}}
        except Exception as e:
            return {"code": 1, "message": str(e), "data": {}}

    def delete(self, filelist: List[str]) -> Dict:
        try:
            self._ensure_login()
            if not filelist:
                return {"code": 0, "message": "success", "data": {}}
            task_infos: List[Dict[str, Any]] = []
            for fid in filelist:
                info = self._get_file_info(fid)
                if not info:
                    continue
                task_infos.append(
                    {
                        "fileId": str(info.get("fileId", fid)),
                        "fileName": info.get("fileName", "") or "",
                        "isFolder": 1 if info.get("isFolder") else 0,
                    }
                )
            if not task_infos:
                return {"code": 0, "message": "success", "data": {}}

            task_id = self._open_batch_create_task("DELETE", task_infos, "")
            tries = 0
            while True:
                j = self._open_batch_check_task("DELETE", task_id)
                status = j.get("taskStatus")
                if status in (4, "4"):
                    break
                if status in (5, "5", -1, "-1"):
                    msg = j.get("taskErrorMsg") or j.get("res_message") or j.get("msg") or ""
                    raise RuntimeError(str(msg or "删除失败"))
                tries += 1
                if tries > 120:
                    raise RuntimeError("删除超时")
                time.sleep(0.5)

            for it in task_infos:
                fid = str(it.get("fileId") or "")
                if not fid:
                    continue
                tries2 = 0
                while tries2 < 6:
                    if not self._get_file_info(fid):
                        break
                    tries2 += 1
                    time.sleep(0.6)
                self._get_file_info(fid)
            return {"code": 0, "message": "success", "data": {}}
        except Exception as e:
            return {"code": 1, "message": str(e), "data": {}}

    def _get_file_info(self, file_id: str) -> Optional[Dict[str, Any]]:
        try:
            self._ensure_login()
        except Exception:
            return None
        url = f"{self.HOST_URL}/v2/getFileInfo.action"
        resp = self._session.get(url, params={"fileId": str(file_id)}, timeout=15)
        if resp.status_code != 200:
            return None
        try:
            j = resp.json()
        except Exception:
            return None
        if not isinstance(j, dict):
            return None
        if j.get("errorCode") or j.get("errorMsg") or j.get("res_code") not in (None, 0, "0"):
            return None
        if j.get("success") is False:
            return None
        if "fileId" not in j:
            return None
        j["isFolder"] = bool(j.get("isFolder")) or str(j.get("isFolder", "")).strip() == "1"
        return j

    def get_fids(self, file_paths: List[str]) -> List[Dict]:
        try:
            self._ensure_login()
        except Exception:
            return []
        result: List[Dict[str, str]] = []
        for p in file_paths:
            p_norm = re.sub(r"/{2,}", "/", f"/{p}".strip())
            if p_norm == "/":
                result.append({"file_path": "/", "fid": "0"})
                continue
            parts = [x for x in p_norm.split("/") if x]
            parent_id = "-11"
            ok = True
            for name in parts:
                found = self._find_child_folder(parent_id, name)
                if not found:
                    ok = False
                    break
                parent_id = found
            if ok:
                result.append({"file_path": p_norm, "fid": str(parent_id)})
        return result

    def _open_batch_create_task(self, task_type: str, task_infos: List[Dict[str, Any]], target_folder_id: str = "") -> str:
        self._ensure_login()
        url = f"{self.HOST_URL}/api/open/batch/createBatchTask.action"
        data: Dict[str, Any] = {"type": task_type, "taskInfos": json.dumps(task_infos, ensure_ascii=False)}
        if target_folder_id:
            data["targetFolderId"] = str(target_folder_id)
        resp = self._request("POST", url, data=data, timeout=15, raise_status=False)
        resp.raise_for_status()
        try:
            j = resp.json()
        except Exception:
            j = None
        if isinstance(j, dict):
            if int(j.get("res_code", 1)) != 0:
                raise RuntimeError(str(j.get("res_message") or j.get("msg") or "创建任务失败"))
            task_id = str(j.get("taskId") or j.get("task_id") or j.get("data") or "")
            if task_id:
                return task_id
        task_id = (resp.text or "").strip().strip('"').strip("'")
        if not task_id:
            raise RuntimeError("创建任务失败")
        return task_id

    def _open_batch_check_task(self, task_type: str, task_id: str) -> Dict[str, Any]:
        self._ensure_login()
        url = f"{self.HOST_URL}/api/open/batch/checkBatchTask.action"
        resp = self._request("POST", url, data={"type": task_type, "taskId": task_id}, timeout=15, raise_status=False)
        resp.raise_for_status()
        j = resp.json()
        if not isinstance(j, dict):
            raise RuntimeError("查询任务失败")
        if int(j.get("res_code", 0) or 0) not in (0,):
            raise RuntimeError(str(j.get("res_message") or j.get("msg") or "查询任务失败"))
        return j
