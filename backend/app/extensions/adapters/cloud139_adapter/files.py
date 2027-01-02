"""China Mobile personal disk operations and folder lookup."""
from __future__ import annotations

import re
import time
from typing import Any, Dict, List

from .client import Cloud139Client


class Cloud139Files(Cloud139Client):
    def _list_disk_dir(self, parent_file_id: str = "/", *, cursor: str | None = None) -> dict[str, Any]:
        body = {
            "pageInfo": {"pageSize": 100, "pageCursor": cursor},
            "orderBy": "updated_at",
            "orderDirection": "DESC",
            "parentFileId": parent_file_id or "/",
            "imageThumbnailStyleList": ["Small", "Large"],
        }
        self._debug_log_json("disk.request", body)
        data = self._personal_kd_post("/hcy/file/list", body, parent_file_id or "/")
        self._debug_log_json("disk.response", data)
        if not isinstance(data, dict):
            raise RuntimeError("获取目录列表失败")
        return data

    def ls_dir(self, pdir_fid: str, max_items: int = 0, **kwargs) -> Dict:
        try:
            parent_file_id = "/" if str(pdir_fid or "") in ("", "0", "/", "root") else str(pdir_fid)
            items: list[dict[str, Any]] = []
            cursor = None
            while True:
                payload = self._list_disk_dir(parent_file_id, cursor=cursor)
                batch = payload.get("items") or payload.get("fileList") or []
                for item in batch:
                    is_dir = str(item.get("fileType") or item.get("category") or "").lower() == "folder"
                    size = item.get("size")
                    try:
                        size = int(size) if size is not None else 0
                    except Exception:
                        size = 0
                    items.append(
                        {
                            "fid": str(item.get("fileId") or item.get("id") or ""),
                            "file_name": str(item.get("name") or item.get("fileName") or ""),
                            "dir": is_dir,
                            "size": size,
                            "updated_at": self._parse_timestamp(item.get("updatedAt") or item.get("updateTime")),
                            "share_fid_token": "",
                        }
                    )
                    if max_items > 0 and len(items) >= max_items:
                        return {"code": 0, "message": "success", "data": {"list": items[:max_items]}}
                cursor = payload.get("nextPageCursor") or ((payload.get("pageInfo") or {}).get("nextPageCursor"))
                if not cursor or not batch:
                    break
            return {"code": 0, "message": "success", "data": {"list": items}}
        except Exception as exc:
            return {"code": 1, "message": str(exc), "data": {"list": []}}

    def _find_child_folder(self, parent_id: str, folder_name: str) -> str:
        listing = self.ls_dir(parent_id, max_items=0)
        for item in (((listing or {}).get("data") or {}).get("list") or []):
            if not item.get("dir"):
                continue
            if str(item.get("file_name") or "") == str(folder_name):
                return str(item.get("fid") or "")
        return ""

    def mkdir(self, dir_path: str) -> Dict:
        try:
            normalized = re.sub(r"/{2,}", "/", f"/{str(dir_path or '').strip()}").rstrip("/")
            if normalized in ("", "/"):
                return {"code": 0, "message": "success", "data": {"fid": "0"}}
            parent_id = "/"
            for name in [seg for seg in normalized.split("/") if seg]:
                exists = self._find_child_folder(parent_id, name)
                if exists:
                    parent_id = exists
                    continue
                body = {"parentFileId": parent_id or "/", "name": name, "type": "folder"}
                data = self._personal_kd_post("/hcy/file/create", body, parent_id or "/")
                new_fid = str((data or {}).get("fileId") or (data or {}).get("id") or "")
                if not new_fid:
                    raise RuntimeError("创建目录失败")
                parent_id = new_fid
            return {"code": 0, "message": "success", "data": {"fid": str(parent_id if parent_id != "/" else "0")}}
        except Exception as exc:
            return {"code": 1, "message": str(exc), "data": {}}

    def rename(self, fid: str, file_name: str) -> Dict:
        try:
            data = self._personal_kd_post("/hcy/file/update", {"fileId": str(fid), "name": str(file_name)}, "/")
            return {"code": 0, "message": "success", "data": data or {}}
        except Exception as exc:
            return {"code": 1, "message": str(exc), "data": {}}

    def delete(self, filelist: List[str]) -> Dict:
        try:
            if not filelist:
                return {"code": 0, "message": "success", "data": {}}
            data = self._personal_kd_post("/hcy/recyclebin/batchTrash", {"fileIds": [str(x) for x in filelist if str(x).strip()]}, "/")
            task_id = str((data or {}).get("taskId") or (data or {}).get("taskID") or "")
            if task_id:
                for _ in range(10):
                    time.sleep(1)
                    task = self._personal_kd_post("/hcy/task/get", {"taskId": task_id}, "/")
                    status = str((task or {}).get("status") or (task or {}).get("taskStatus") or "")
                    if status in ("success", "2"):
                        break
                    if status in ("failed", "3"):
                        raise RuntimeError("删除任务失败")
            return {"code": 0, "message": "success", "data": {}}
        except Exception as exc:
            return {"code": 1, "message": str(exc), "data": {}}

    def get_fids(self, file_paths: List[str]) -> List[Dict]:
        result: list[dict[str, str]] = []
        for path in file_paths or []:
            normalized = re.sub(r"/{2,}", "/", f"/{str(path or '').strip()}").rstrip("/")
            if normalized in ("", "/"):
                result.append({"file_path": "/", "fid": "0"})
                continue
            parent_id = "/"
            ok = True
            for name in [seg for seg in normalized.split("/") if seg]:
                found = self._find_child_folder(parent_id, name)
                if not found:
                    ok = False
                    break
                parent_id = found
            if ok:
                result.append({"file_path": normalized, "fid": str(parent_id if parent_id != "/" else "0")})
        return result
