"""123Pan personal directory listings, paths and file operations."""

import re
from typing import Dict, List

from .account import Pan123Account


class Pan123Files(Pan123Account):
    def ls_dir(self, pdir_fid: str, max_items: int = 0, **kwargs) -> Dict:
        if not self._ensure_login():
            return {"code": 401, "message": "未登录或登录失败", "data": {"list": []}}
        try:
            parent_id = int(pdir_fid or 0)
        except Exception:
            parent_id = 0
        params = {
            "driveId": "0",
            "limit": "100",
            "next": "0",
            "orderBy": "file_id",
            "orderDirection": "desc",
            "parentFileId": str(parent_id),
            "trashed": "false",
            "SearchData": "",
            "Page": "1",
            "OnlyLookAbnormalFile": "0",
        }
        resp = self._request("GET", "/b/api/file/list/new", params=params, timeout=30)
        if resp.get("code") != 0:
            resp = self._request("GET", "/api/file/list/new", params=params, timeout=30)
        if resp.get("code") != 0:
            return {"code": resp.get("code", 500), "message": resp.get("message", ""), "data": {"list": []}}
        info_list = (resp.get("data") or {}).get("InfoList") or []
        converted = [self._convert_dir_item(i) for i in info_list]
        if max_items > 0:
            converted = converted[:max_items]
        return {"code": 0, "message": "ok", "data": {"list": converted}, "metadata": {"_total": len(converted)}}

    def _convert_dir_item(self, item: Dict) -> Dict:
        is_dir = int(item.get("Type", 0)) == 1
        updated_at = self._parse_time_to_ts(item.get("UpdateAt") or item.get("CreateAt") or item.get("TrashedAt"))
        return {
            "fid": str(item.get("FileId", "0")),
            "file_name": item.get("FileName", ""),
            "file_type": 0 if is_dir else 1,
            "dir": is_dir,
            "size": item.get("Size", 0),
            "updated_at": updated_at,
            "obj_category": 0,
        }

    def _mkdir_under(self, parent_fid: int, name: str) -> Dict:
        if not self._ensure_login():
            return {"code": 401, "message": "未登录或登录失败", "data": None}
        payload = {
            "driveId": 0,
            "etag": "",
            "fileName": name,
            "parentFileId": parent_fid,
            "size": 0,
            "type": 1,
            "duplicate": 1,
            "NotReuse": True,
            "event": "newCreateFolder",
            "operateType": 1,
        }
        return self._request("POST", "/a/api/file/upload_request", json_data=payload, timeout=30)

    def mkdir(self, dir_path: str) -> Dict:
        dir_path = re.sub(r"/{2,}", "/", f"/{dir_path}".strip())
        if dir_path in ("/", ""):
            return {"code": 0, "data": {"fid": "0"}}
        parts = [p for p in dir_path.split("/") if p]
        current_fid = 0
        current_path = ""
        for name in parts:
            current_path = f"{current_path}/{name}" if current_path else f"/{name}"
            cached = self.savepath_fid.get(current_path)
            if cached:
                try:
                    current_fid = int(cached)
                    continue
                except Exception:
                    pass
            children = self.ls_dir(str(current_fid), max_items=2000)
            found = None
            if children.get("code") == 0:
                for it in children.get("data", {}).get("list", []):
                    if it.get("dir") and it.get("file_name") == name:
                        found = it
                        break
            if found:
                current_fid = int(found["fid"])
                self.savepath_fid[current_path] = str(current_fid)
                continue
            created = self._mkdir_under(current_fid, name)
            if created.get("code") != 0:
                return {"code": created.get("code", 500), "message": created.get("message", "创建目录失败")}
            info = (created.get("data") or {}).get("Info") or {}
            current_fid = int(info.get("FileId", 0))
            self.savepath_fid[current_path] = str(current_fid)
        return {"code": 0, "message": "ok", "data": {"fid": str(current_fid)}}

    def rename(self, fid: str, file_name: str) -> Dict:
        if not self._ensure_login():
            return {"code": 401, "message": "未登录或登录失败", "data": None}
        payload = {
            "driveId": 0,
            "fileId": int(fid),
            "fileName": file_name,
            "event": "fileRename",
            "operateType": 1,
        }
        resp = self._request("POST", "/b/api/file/rename", json_data=payload, timeout=30)
        if resp.get("code") == 0:
            return {"code": 0, "message": "ok", "data": resp.get("data")}
        return {"code": resp.get("code", 500), "message": resp.get("message", "重命名失败"), "data": resp.get("data")}

    def delete(self, filelist: List[str]) -> Dict:
        if not self._ensure_login():
            return {"code": 401, "message": "未登录或登录失败", "data": None}
        payload = {
            "driveId": 0,
            "fileTrashInfoList": [{"FileId": int(fid)} for fid in filelist],
            "operation": True,
        }
        resp = self._request("POST", "/a/api/file/trash", json_data=payload, timeout=30)
        if resp.get("code") != 0:
            resp = self._request("POST", "/b/api/file/trash", json_data=payload, timeout=30)
        if resp.get("code") == 0:
            return {"code": 0, "message": "ok", "data": resp.get("data")}
        return {"code": resp.get("code", 500), "message": resp.get("message", "删除失败"), "data": resp.get("data")}

    def get_fids(self, file_paths: List[str]) -> List[Dict]:
        if not self._ensure_login():
            return []
        results: List[Dict] = []
        for p in file_paths:
            p = re.sub(r"/{2,}", "/", f"/{p}".strip())
            if p in ("/", ""):
                results.append({"file_path": "/", "fid": "0"})
                continue
            if p in self.savepath_fid:
                results.append({"file_path": p, "fid": self.savepath_fid[p]})
                continue
            parts = [x for x in p.split("/") if x]
            current_fid = 0
            current_path = ""
            ok = True
            for name in parts:
                current_path = f"{current_path}/{name}" if current_path else f"/{name}"
                cached = self.savepath_fid.get(current_path)
                if cached:
                    try:
                        current_fid = int(cached)
                        continue
                    except Exception:
                        pass
                children = self.ls_dir(str(current_fid), max_items=2000)
                if children.get("code") != 0:
                    ok = False
                    break
                found = None
                for it in children.get("data", {}).get("list", []):
                    if it.get("dir") and it.get("file_name") == name:
                        found = it
                        break
                if not found:
                    ok = False
                    break
                current_fid = int(found["fid"])
                self.savepath_fid[current_path] = str(current_fid)
            if ok:
                results.append({"file_path": p, "fid": str(current_fid)})
        return results
