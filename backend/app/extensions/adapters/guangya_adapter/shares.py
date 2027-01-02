"""Guangya links, access tokens and public share contents."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from .responses import (
    _deep_get,
    _extract_message,
    _extract_data,
    _extract_items,
    _clean_text,
    _is_success,
)
from .storage import GuangyaStorage


class GuangyaShares(GuangyaStorage):
    def extract_url(self, url: str) -> Tuple[Optional[str], str, Any, List]:
        raw = _clean_text(url)
        if not raw:
            return None, "", "0", []
        normalized = unquote(raw.replace("？", "?").replace("＆", "&"))
        compact = re.sub(r"\s+", "", normalized)

        passcode = ""
        for pat in (
            r"[（(]提取码[：:]\s*([a-zA-Z0-9]{4,8})[)）]",
            r"[（(]访问码[：:]\s*([a-zA-Z0-9]{4,8})[)）]",
            r"提取码[：:]\s*([a-zA-Z0-9]{4,8})",
            r"访问码[：:]\s*([a-zA-Z0-9]{4,8})",
        ):
            match = re.search(pat, compact, re.IGNORECASE)
            if not match:
                continue
            passcode = _clean_text(match.group(1))
            compact = compact.replace(match.group(0), "", 1)
            break

        extracted_url = ""
        match = re.search(r"(https?://[^\s]*guangyapan\.com[^\s]*)", compact, re.IGNORECASE)
        if match:
            extracted_url = match.group(1)
        elif "guangyapan.com" in compact.lower():
            extracted_url = compact if compact.startswith("http") else f"https://{compact.lstrip('/')}"
        else:
            extracted_url = raw

        parsed = urlparse(extracted_url)
        query = parse_qs(parsed.query or "")
        if not passcode:
            for key in ("pwd", "code", "passcode", "accessCode"):
                value = query.get(key) or []
                if value and _clean_text(value[0]):
                    passcode = _clean_text(value[0])
                    break

        share_id = ""
        for key in ("shareId", "share_id", "id", "sid"):
            value = query.get(key) or []
            if value and _clean_text(value[0]):
                share_id = _clean_text(value[0])
                break
        if not share_id:
            path = parsed.path or ""
            patterns = (
                r"/share/([A-Za-z0-9_-]+)",
                r"/s/([A-Za-z0-9_-]+)",
                r"/link/([A-Za-z0-9_-]+)",
                r"/download/([A-Za-z0-9_-]+)",
            )
            for pat in patterns:
                match = re.search(pat, path, re.IGNORECASE)
                if match:
                    share_id = _clean_text(match.group(1))
                    break

        pdir_fid = "0"
        for key in ("parentId", "parent_id", "pdir_fid", "fid", "fileId"):
            value = query.get(key) or []
            if value and _clean_text(value[0]):
                pdir_fid = self._normalize_output_fid(value[0])
                break
        if pdir_fid == "0":
            fragment = _clean_text(parsed.fragment)
            fragment_query = parse_qs(urlparse(fragment).query or "")
            for key in ("parentId", "parent_id", "pdir_fid", "fid", "fileId"):
                value = fragment_query.get(key) or []
                if value and _clean_text(value[0]):
                    pdir_fid = self._normalize_output_fid(value[0])
                    break
        if pdir_fid == "0":
            fragment = _clean_text(parsed.fragment)
            for pat in (r"(?:^|/)list/share/([A-Za-z0-9_-]+)", r"(?:^|/)share/([A-Za-z0-9_-]+)"):
                match = re.search(pat, fragment, re.IGNORECASE)
                if match:
                    pdir_fid = self._normalize_output_fid(match.group(1))
                    break

        return (share_id or None), passcode, pdir_fid, []

    def _extract_access_token(self, payload: Any) -> str:
        data = _extract_data(payload)
        if isinstance(data, str):
            return _clean_text(data)
        if isinstance(data, dict):
            token = _deep_get(data, "access_token", "accessToken", "token")
            if token:
                return _clean_text(token)
        if isinstance(payload, str):
            return _clean_text(payload)
        if isinstance(payload, dict):
            token = _deep_get(payload, "access_token", "accessToken", "token")
            if token:
                return _clean_text(token)
        return ""

    def get_stoken(self, pwd_id: str, passcode: str = "") -> Dict:
        if not pwd_id:
            return {"status": 400, "message": "分享链接无效", "data": {}}
        summary_payload = self._client.share_summary(pwd_id)
        if not _is_success(summary_payload):
            return {"status": 404, "message": _extract_message(summary_payload, "分享不存在或已失效"), "data": {}}
        access_payload = self._client.share_access_token(pwd_id, passcode or "")
        access_token = self._extract_access_token(access_payload)
        if not access_token:
            message = _extract_message(access_payload, "提取码错误或分享不可访问")
            return {"status": 403 if passcode else 400, "message": message, "data": {}}
        stoken = json.dumps({"share_id": pwd_id, "access_token": access_token, "code": passcode or ""}, ensure_ascii=False)
        return {"status": 200, "message": "success", "data": {"stoken": stoken}}

    def _parse_stoken(self, stoken: str, pwd_id: str, passcode: str = "") -> dict[str, Any]:
        try:
            payload = json.loads(stoken) if stoken else {}
        except json.JSONDecodeError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        access_token = _clean_text(payload.get("access_token"))
        if not access_token:
            token_payload = self.get_stoken(pwd_id, passcode)
            stoken_text = _clean_text(_deep_get((token_payload or {}).get("data") or {}, "stoken"))
            if stoken_text:
                try:
                    nested = json.loads(stoken_text)
                except json.JSONDecodeError:
                    nested = {}
                if isinstance(nested, dict):
                    payload.update({k: v for k, v in nested.items() if v is not None})
                    access_token = _clean_text(payload.get("access_token"))
        return payload

    def _list_share_items(self, access_token: str, parent_id: str = "") -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page = 1
        page_size = 50
        while True:
            payload = self._client.share_files_list(access_token, parent_id=parent_id, page=page, page_size=page_size)
            if not _is_success(payload):
                raise RuntimeError(_extract_message(payload, "获取分享文件列表失败"))
            batch = _extract_items(payload)
            if not batch:
                break
            items.extend(batch)
            if len(batch) < page_size:
                break
            page += 1
            if page > 200:
                break
        return items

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
        token_payload = self._parse_stoken(stoken, pwd_id)
        access_token = _clean_text(token_payload.get("access_token"))
        if not access_token:
            return {"code": 1, "message": "分享访问令牌获取失败", "data": {"list": []}}
        parent_id = "" if _clean_text(pdir_fid) in {"", "0", "/", "root"} else _clean_text(pdir_fid)
        try:
            raw_items = self._list_share_items(access_token, parent_id=parent_id)
        except Exception as exc:
            return {"code": 1, "message": str(exc), "data": {"list": []}}
        data_list: list[dict[str, Any]] = []
        for item in raw_items:
            fid = self._pick_item_id(item)
            name = self._pick_name(item)
            is_dir = self._pick_is_dir(item)
            pid = self._pick_parent_id(item)
            data_list.append(
                {
                    "fid": fid,
                    "file_name": name,
                    "dir": is_dir,
                    "size": self._pick_size(item),
                    "updated_at": self._pick_updated_at(item),
                    "share_fid_token": json.dumps(
                        {
                            "pid": pid,
                            "dir": 1 if is_dir else 0,
                            "name": name,
                        },
                        ensure_ascii=False,
                    ),
                }
            )
        data: dict[str, Any] = {"list": data_list, "full_path": []}
        if parent_id:
            data["resolved_pdir_fid"] = self._normalize_output_fid(parent_id)
        return {"code": 0, "message": "success", "data": data}
