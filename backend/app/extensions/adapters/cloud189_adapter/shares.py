"""Tianyi link resolution, share tokens and directory traversal."""

import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse, unquote

from .share_api import Cloud189ShareAPI

logger = logging.getLogger(__package__)


class Cloud189Shares(Cloud189ShareAPI):
    def extract_url(self, url: str) -> Tuple[Optional[str], str, Any, List]:
        if not url:
            return None, "", 0, []
        raw = str(url).strip()
        normalized = raw.replace("？", "?").replace("＆", "&")
        compact = re.sub(r"\s+", "", normalized)
        try:
            compact = unquote(compact)
        except Exception:
            pass

        passcode = ""
        access_patterns = [
            r"[（(]访问码[：:]\s*([a-zA-Z0-9]{4})[)）]",
            r"[（(]提取码[：:]\s*([a-zA-Z0-9]{4})[)）]",
            r"访问码[：:]\s*([a-zA-Z0-9]{4})",
            r"提取码[：:]\s*([a-zA-Z0-9]{4})",
            r"[（(]([a-zA-Z0-9]{4})[)）]",
        ]
        for pat in access_patterns:
            m = re.search(pat, compact)
            if not m:
                continue
            passcode = (m.group(1) or "").strip()
            compact = compact.replace(m.group(0), "", 1)
            break

        extracted_url = ""
        url_patterns = [
            r"(https?://cloud\.189\.cn/web/share\?[^\s]+)",
            r"(https?://cloud\.189\.cn/t/[a-zA-Z0-9]+[^\s]*)",
            r"(https?://h5\.cloud\.189\.cn/share\.html#/t/[a-zA-Z0-9]+[^\s]*)",
            r"(https?://[^/]+/web/share\?[^\s]+)",
            r"(https?://[^/]+/t/[a-zA-Z0-9]+[^\s]*)",
            r"(https?://[^/]+/share\.html[^\s]*)",
            r"(https?://content\.21cn\.com[^\s]+)",
        ]
        for pat in url_patterns:
            m = re.search(pat, compact)
            if m:
                extracted_url = m.group(1)
                break
        if not extracted_url:
            m = re.search(r"(https?://[^\s]+)", normalized)
            if m:
                extracted_url = m.group(1)
        if not extracted_url:
            extracted_url = raw

        parsed = urlparse(extracted_url)
        qs = parse_qs(parsed.query or "")
        if not passcode:
            passcode = (qs.get("pwd") or qs.get("passcode") or qs.get("accessCode") or [""])[0] or ""

        code = ""
        if "content.21cn.com" in (parsed.netloc or ""):
            try:
                frag = parsed.fragment or ""
                if "?" in frag:
                    frag_qs = parse_qs(frag.split("?", 1)[1])
                    code = (frag_qs.get("shareCode") or [""])[0] or ""
            except Exception:
                code = ""
        if not code and (parsed.path or "") == "/web/share":
            code = (qs.get("code") or [""])[0] or ""
        if not code and (parsed.path or "").startswith("/t/"):
            code = (parsed.path or "").split("/")[-1] or ""
        if not code and (parsed.fragment or "") and "/t/" in (parsed.fragment or ""):
            code = (parsed.fragment or "").split("/")[-1] or ""
        if not code and "share.html" in (parsed.path or "") and (parsed.fragment or ""):
            parts = (parsed.fragment or "").split("/")
            code = parts[-1] if parts else ""

        pdir_fid = "0"
        frag = (parsed.fragment or "").strip()
        if frag:
            m = re.search(r"(?:^|/)list/share/([^/?#]+)", frag)
            if m:
                pdir_fid = str(m.group(1) or "0")
        return code or None, passcode, pdir_fid, []

    def get_stoken(self, pwd_id: str, passcode: str = "") -> Dict:
        if not pwd_id:
            return {"status": 400, "message": "分享链接无效", "data": {}}
        try:
            share_code = pwd_id
            meta2 = self._get_share_info_by_code_v2(share_code)
            if meta2:
                share_mode = str(meta2.get("shareMode") or "3")
                share_id = str(meta2.get("shareId") or "")
                if share_mode == "1":
                    if not passcode:
                        return {"status": 400, "message": "提取码不能为空", "data": {}}
                    checked = self._check_access_code(share_code, passcode or "")
                    if not checked:
                        logger.warning(
                            "[cloud189] get_stoken access_code_invalid share=%s share_mode=%s",
                            self._tail(share_code),
                            share_mode,
                        )
                        return {"status": 403, "message": "提取码错误", "data": {}}
                    share_id = checked
                if not share_id:
                    logger.warning(
                        "[cloud189] get_stoken share_id_empty share=%s share_mode=%s file_id=%s",
                        self._tail(share_code),
                        share_mode,
                        self._tail(str(meta2.get("fileId") or "")),
                    )
                stoken_obj = {
                    "shareId": share_id,
                    "shareMode": share_mode,
                    "rootFileId": meta2.get("fileId"),
                    "isFolder": bool(meta2.get("isFolder")),
                    "accessCode": passcode or "",
                }
                return {"status": 200, "data": {"stoken": json.dumps(stoken_obj, ensure_ascii=False)}}

            logger.warning(
                "[cloud189] get_stoken fallback_web_share share=%s passcode=%s",
                self._tail(share_code),
                self._mask_passcode(passcode),
            )
            html = self._fetch_share_page(pwd_id)
            meta = self._parse_share_page(html)
            if meta.get("invalid") == "1":
                return {"status": 404, "message": "分享不存在或已失效", "data": {}}
            share_id = meta.get("shareId") or ""
            is_file = meta.get("is_file") == "1"
            if not share_id:
                logger.warning(
                    "[cloud189] get_stoken parse_share_page_failed share=%s body=%s",
                    self._tail(share_code),
                    self._snippet(html),
                )
                return {"status": 404, "message": "解析分享失败", "data": {}}
            if is_file:
                ok = self._verify_share_file(share_id, passcode or "")
                if ok:
                    return {"status": 200, "data": {"stoken": passcode or ""}}
                if not passcode:
                    return {"status": 400, "message": "提取码不能为空", "data": {}}
                return {"status": 403, "message": "提取码错误", "data": {}}
            verify_code = meta.get("verifyCode") or ""
            if not verify_code:
                return {"status": 404, "message": "解析分享失败", "data": {}}
            ok, need_pwd = self._verify_share_folder(share_id, verify_code, passcode or "")
            if ok:
                return {"status": 200, "data": {"stoken": passcode or ""}}
            if need_pwd and not passcode:
                return {"status": 400, "message": "提取码不能为空", "data": {}}
            return {"status": 403, "message": "提取码错误", "data": {}}
        except Exception as e:
            return {"status": 500, "message": str(e), "data": {}}

    def _build_share_full_path_by_code_v2(
        self, share_meta: Dict[str, Any], root_file_id: str, target_file_id: str, access_code: str
    ) -> List[Dict[str, str]]:
        root_id = str(root_file_id or "")
        target_id = str(target_file_id or "")
        if not root_id or not target_id or target_id in ("0", "root", "/") or target_id == root_id:
            return []

        q: List[str] = [root_id]
        idx = 0
        parent: Dict[str, str] = {root_id: ""}
        name: Dict[str, str] = {root_id: str(share_meta.get("fileName") or "")}

        max_nodes = 400
        while idx < len(q) and len(parent) < max_nodes and target_id not in parent:
            cur = q[idx]
            idx += 1
            try:
                items = self._list_share_dir_by_code_v2(share_meta, cur, access_code)
            except Exception:
                continue
            for it in items:
                try:
                    if not it.get("isFolder"):
                        continue
                    cid = str(it.get("id") or "")
                    if not cid or cid in parent:
                        continue
                    parent_id = str(it.get("parentId") or cur)
                    parent[cid] = parent_id
                    name[cid] = str(it.get("name") or "")
                    q.append(cid)
                except Exception:
                    continue

        if target_id not in parent:
            return []

        path: List[Dict[str, str]] = []
        cur = target_id
        guard = 0
        while cur and cur != root_id and guard < 50:
            guard += 1
            path.insert(0, {"fid": cur, "file_name": name.get(cur, "")})
            cur = parent.get(cur, "")
        return path

    def get_detail(
        self,
        pwd_id: str,
        stoken: str,
        pdir_fid: str,
        _fetch_share: int = 0,
        fetch_share_full_path: int = 0,
    ) -> Dict:
        if not pwd_id:
            return {"code": 1, "message": "分享链接无效", "data": {"list": []}}
        share_code = pwd_id
        meta2 = self._get_share_info_by_code_v2(share_code)
        if meta2:
            access_code = ""
            share_id = str(meta2.get("shareId") or "")
            share_mode = str(meta2.get("shareMode") or "3")
            root_file_id = str(meta2.get("fileId") or "")
            try:
                st = json.loads(stoken) if stoken and stoken.strip().startswith("{") else {}
                if isinstance(st, dict):
                    access_code = str(st.get("accessCode") or "")
                    token_share_id = str(st.get("shareId") or "").strip()
                    token_share_mode = str(st.get("shareMode") or "").strip()
                    token_root_file_id = str(st.get("rootFileId") or "").strip()
                    if token_share_id and not share_id:
                        share_id = token_share_id
                    if token_share_mode:
                        share_mode = token_share_mode
                    if token_root_file_id and not root_file_id:
                        root_file_id = token_root_file_id
            except Exception:
                access_code = ""
            file_id = root_file_id if not pdir_fid or str(pdir_fid) in ("0", "root", "/") else str(pdir_fid)
            resolved_pdir_fid: str | None = None
            try:
                share_meta = {"shareId": share_id, "shareMode": share_mode}
                items = self._list_share_dir_by_code_v2(share_meta, file_id, access_code, is_folder=True)
                if (not items) and file_id and (file_id != root_file_id) and str(file_id) not in ("0", "root", "/"):
                    file_items = self._list_share_dir_by_code_v2(share_meta, file_id, access_code, is_folder=False)
                    if file_items:
                        parent_id = str(file_items[0].get("parentId") or "").strip()
                        if parent_id and parent_id != file_id:
                            resolved_pdir_fid = parent_id
                            file_id = parent_id
                            items = self._list_share_dir_by_code_v2(share_meta, file_id, access_code, is_folder=True)
            except Exception as e:
                return {"code": 1, "message": str(e) or "解析分享失败", "data": {"list": []}}
            parent_id = str(file_id)
            data_list: List[Dict[str, Any]] = []
            for it in items:
                name = it.get("name") or ""
                is_folder = bool(it.get("isFolder"))
                pid = str(it.get("parentId") or parent_id)
                token = json.dumps({"pid": pid, "dir": 1 if is_folder else 0, "name": name}, ensure_ascii=False)
                try:
                    size = int(it.get("size") or 0)
                except Exception:
                    size = 0
                data_list.append(
                    {
                        "fid": str(it.get("id", "")),
                        "file_name": name,
                        "dir": bool(is_folder),
                        "size": size,
                        "updated_at": self._parse_time_to_ts(it.get("lastOpTime") or it.get("createDate")),
                        "share_fid_token": token,
                    }
                )
            full_path: List[Dict[str, str]] = []
            if fetch_share_full_path:
                try:
                    share_meta = {"shareId": share_id, "shareMode": share_mode, "fileName": str(meta2.get("fileName") or "")}
                    full_path = self._build_share_full_path_by_code_v2(share_meta, root_file_id, file_id, access_code)
                except Exception:
                    full_path = []
            data: Dict[str, Any] = {"list": data_list, "full_path": full_path}
            if resolved_pdir_fid:
                data["resolved_pdir_fid"] = resolved_pdir_fid
            return {"code": 0, "message": "success", "data": data}

        html = self._fetch_share_page(pwd_id)
        meta = self._parse_share_page(html)
        if meta.get("invalid") == "1":
            return {"code": 1, "message": "分享不存在或已失效", "data": {"list": []}}
        share_id = meta.get("shareId") or ""
        if not share_id:
            return {"code": 1, "message": "解析分享失败", "data": {"list": []}}
        if meta.get("is_file") == "1":
            info = self._get_share_file_info(share_id, stoken or "")
            if not info:
                return {"code": 1, "message": "提取码错误或资源不可访问", "data": {"list": []}}
            item = {
                "fid": str(info.get("fileId", "")),
                "file_name": info.get("fileName", "") or "",
                "dir": False,
                "size": info.get("fileSize", 0) or 0,
                "updated_at": 0,
                "share_fid_token": json.dumps(
                    {"pid": "0", "dir": 0, "name": info.get("fileName", "") or ""},
                    ensure_ascii=False,
                ),
            }
            return {"code": 0, "message": "success", "data": {"list": [item], "full_path": []}}
        verify_code = meta.get("verifyCode") or ""
        if not verify_code:
            return {"code": 1, "message": "解析分享失败", "data": {"list": []}}
        try:
            parent_id = str(pdir_fid or "0")
        except Exception:
            parent_id = "0"
        items = self._list_share_dir(share_id, verify_code, stoken or "", parent_id)
        data_list: List[Dict[str, Any]] = []
        for it in items:
            name = it.get("fileName") or ""
            is_folder = bool(it.get("isFolder")) or str(it.get("isFolder", "")).strip() == "1"
            token = json.dumps({"pid": parent_id, "dir": 1 if is_folder else 0, "name": name})
            data_list.append(
                {
                    "fid": str(it.get("fileId", "")),
                    "file_name": name,
                    "dir": bool(is_folder),
                    "size": it.get("fileSize", 0) or 0,
                    "updated_at": self._parse_time_to_ts(it.get("lastOpTime") or it.get("createTime")),
                    "share_fid_token": token,
                }
            )
        return {"code": 0, "message": "success", "data": {"list": data_list, "full_path": []}}
