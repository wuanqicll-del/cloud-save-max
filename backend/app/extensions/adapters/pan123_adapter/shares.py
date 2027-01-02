"""123Pan public share access and directory tree traversal."""

import json
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse
from collections import deque

from .client import Pan123Client


class Pan123Shares(Pan123Client):
    def extract_url(self, url: str) -> Tuple[Optional[str], str, Any, List]:
        share_key = None
        passcode = ""
        pdir_fid: Any = 0
        paths: List[Dict[str, str]] = []

        parsed = urlparse(url)
        if parsed.scheme and parsed.netloc:
            self._share_base = f"{parsed.scheme}://{parsed.netloc}"
        qs = parse_qs(parsed.query or "")
        passcode = (qs.get("pwd") or qs.get("passcode") or [""])[0] or ""

        m = re.search(r"/s/([^/?#]+)", parsed.path or "")
        if m:
            share_key = m.group(1)
            share_key = share_key.split(".")[0]

        frag = parsed.fragment or ""
        mfrag = re.search(r"(?:^|/)list/share/(\d+)", frag)
        if mfrag:
            try:
                pdir_fid = int(mfrag.group(1))
            except Exception:
                pdir_fid = 0
        self._last_share_key = share_key or ""
        return share_key, passcode, pdir_fid, paths

    def get_stoken(self, pwd_id: str, passcode: str = "") -> Dict:
        info = self._share_request("GET", f"/gsb/s/{pwd_id}")
        if info.get("info", {}).get("code") != 0:
            return {"status": 404, "message": info.get("info", {}).get("message", "分享不存在"), "data": {}}
        has_pwd = bool(info.get("info", {}).get("data", {}).get("HasPwd"))
        if not has_pwd:
            return {"status": 200, "data": {"stoken": ""}}
        if not passcode:
            return {"status": 400, "message": "提取码不能为空", "data": {}}
        chk = self._share_request("GET", "/gsb/s/pwd-check", params={"shareKey": pwd_id, "pwd": passcode})
        if chk.get("info", {}).get("code") == 0:
            return {"status": 200, "data": {"stoken": passcode}}
        return {"status": 403, "message": chk.get("info", {}).get("message", "提取码错误"), "data": {}}

    def _share_list(self, share_key: str, share_pwd: str, parent_file_id: int) -> List[Dict]:
        list_merge: List[Dict] = []
        next_val: Any = 0
        page = 1
        while True:
            params = {
                "limit": 100,
                "next": next_val or 0,
                "orderBy": "file_name",
                "orderDirection": "asc",
                "shareKey": share_key,
                "ParentFileId": parent_file_id,
                "Page": page,
                "event": "homeListFile",
                "operateType": 1,
            }
            if share_pwd:
                params["SharePwd"] = share_pwd
            resp = self._request("GET", "/b/api/share/get", params=params, base_url=self._share_base, timeout=30)
            if resp.get("code") != 0:
                raise RuntimeError(resp.get("message", "获取分享列表失败"))
            data = resp.get("data") or {}
            info_list = data.get("InfoList") or []
            list_merge.extend(info_list)
            next_val = data.get("Next")
            if next_val in ("-1", -1, None):
                break
            page += 1
        return list_merge

    def _get_share_full_path(self, share_key: str, share_pwd: str, target_dir_fid: int) -> List[Dict[str, str]]:
        cache_key = f"{self._share_base}|{share_key}|{share_pwd}|{target_dir_fid}"
        cached = self._share_path_cache.get(cache_key)
        if cached is not None:
            return cached

        if target_dir_fid in (0, "0", None):
            self._share_path_cache[cache_key] = []
            return []

        try:
            target_dir_fid_int = int(target_dir_fid)
        except Exception:
            self._share_path_cache[cache_key] = []
            return []

        visited_dirs = set()
        parent_map: Dict[int, int] = {}
        name_map: Dict[int, str] = {}

        q = deque([0])
        visited_dirs.add(0)
        list_calls = 0
        max_list_calls = 300

        while q and list_calls < max_list_calls:
            cur = q.popleft()
            try:
                items = self._share_list(share_key, share_pwd, cur)
                list_calls += 1
            except Exception:
                continue

            for it in items:
                try:
                    fid = int(it.get("FileId", 0))
                except Exception:
                    continue
                if fid <= 0:
                    continue
                if fid not in name_map:
                    name_map[fid] = it.get("FileName", "") or ""
                if fid not in parent_map:
                    parent_map[fid] = cur

                if fid == target_dir_fid_int:
                    path_nodes: List[Dict[str, str]] = []
                    node = fid
                    guard = 0
                    while node in parent_map and guard < 200:
                        path_nodes.append({"fid": str(node), "file_name": name_map.get(node, "")})
                        node = parent_map.get(node, 0)
                        guard += 1
                        if node == 0:
                            break
                    path_nodes.reverse()
                    self._share_path_cache[cache_key] = path_nodes
                    return path_nodes

                is_dir = int(it.get("Type", 0)) == 1
                if is_dir and fid not in visited_dirs:
                    visited_dirs.add(fid)
                    q.append(fid)

        self._share_path_cache[cache_key] = []
        return []

    def get_detail(
        self,
        pwd_id: str,
        stoken: str,
        pdir_fid: str,
        _fetch_share: int = 0,
        fetch_share_full_path: int = 0,
    ) -> Dict:
        try:
            parent_id = int(pdir_fid or 0)
        except Exception:
            parent_id = 0
        try:
            info_list = self._share_list(pwd_id, stoken, parent_id)
        except Exception as e:
            return {"code": 500, "message": str(e), "data": {"list": []}}

        converted = [self._convert_share_item(i) for i in info_list]
        full_path = []
        if fetch_share_full_path and parent_id not in (0, "0"):
            try:
                full_path = self._get_share_full_path(pwd_id, stoken, parent_id)
            except Exception:
                full_path = []
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "list": converted,
                "full_path": full_path,
            },
            "metadata": {"_total": len(converted)},
        }

    def _convert_share_item(self, item: Dict) -> Dict:
        is_dir = int(item.get("Type", 0)) == 1
        fid = str(item.get("FileId", "0"))
        file_name = item.get("FileName", "")
        updated_at = self._parse_time_to_ts(item.get("UpdateAt") or item.get("CreateAt") or item.get("TrashedAt"))
        token = {
            "file_id": item.get("FileId"),
            "type": item.get("Type", 0),
            "etag": item.get("Etag", ""),
            "size": item.get("Size", 0),
            "file_name": file_name,
        }
        return {
            "fid": fid,
            "file_name": file_name,
            "file_type": 0 if is_dir else 1,
            "dir": is_dir,
            "size": item.get("Size", 0),
            "updated_at": updated_at,
            "share_fid_token": json.dumps(token, ensure_ascii=False),
            "obj_category": 0,
        }
