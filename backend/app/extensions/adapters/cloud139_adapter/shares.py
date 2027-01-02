"""China Mobile share links, access tokens and shared directories."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from .client import Cloud139Client


class Cloud139Shares(Cloud139Client):
    def extract_url(self, url: str) -> Tuple[Optional[str], str, Any, List]:
        raw = str(url or "").strip()
        if not raw:
            return None, "", "root", []

        text = raw.replace("？", "?").replace("（", "(").replace("）", ")")
        compact = re.sub(r"\s+", "", text)
        try:
            compact = unquote(compact)
        except Exception:
            pass

        passwd = ""
        pwd_patterns = [
            r"passwd=([a-zA-Z0-9]{4,8})",
            r"pwd=([a-zA-Z0-9]{4,8})",
            r"密码[：:]\s*([a-zA-Z0-9]{4,8})",
            r"提取码[：:]\s*([a-zA-Z0-9]{4,8})",
            r"\(([a-zA-Z0-9]{4,8})\)",
        ]
        for pat in pwd_patterns:
            match = re.search(pat, compact, flags=re.I)
            if match:
                passwd = str(match.group(1) or "").strip()
                break

        if re.fullmatch(r"[a-zA-Z0-9_-]{4,64}", raw) and "/" not in raw:
            return raw, passwd, "root", []

        extracted_url = ""
        direct_match = re.search(r"(https?://(?:yun|caiyun)\.139\.com[^\s]*)", text, flags=re.I)
        if direct_match:
            extracted_url = direct_match.group(1)
        elif re.search(r"(?:yun|caiyun)\.139\.com", text, flags=re.I):
            extracted_url = "https://" + re.search(r"((?:yun|caiyun)\.139\.com[^\s]*)", text, flags=re.I).group(1)
        else:
            extracted_url = text

        try:
            parsed = urlparse(extracted_url)
        except Exception:
            return None, passwd, "root", []

        if not parsed.scheme and parsed.path:
            parsed = urlparse("https://" + extracted_url.lstrip("/"))

        pdir_fid = "root"
        frag = str(parsed.fragment or "").strip()
        frag_path, frag_query = (frag.split("?", 1) + [""])[:2] if frag else ("", "")
        frag_qs = parse_qs(frag_query or "")
        generic_share_fid = ""
        if frag_path:
            m_generic = re.search(r"(?:^|/)list/share/([^/?#]+)", frag_path)
            if m_generic:
                generic_share_fid = str(m_generic.group(1) or "").strip()
                if generic_share_fid:
                    pdir_fid = generic_share_fid

        query = parse_qs(parsed.query or "")
        fid_from_query = str((query.get("fid") or [""])[0] or "").strip()
        if fid_from_query and fid_from_query not in ("0", "root"):
            pdir_fid = fid_from_query
        fid_from_frag = str((frag_qs.get("fid") or [""])[0] or "").strip()
        if fid_from_frag and fid_from_frag not in ("0", "root"):
            pdir_fid = fid_from_frag

        link_id = (query.get("linkID") or query.get("linkId") or [""])[0]
        if not link_id and parsed.query and re.fullmatch(r"[a-zA-Z0-9_-]{4,64}", parsed.query):
            link_id = parsed.query
        if not link_id and parsed.fragment and not generic_share_fid:
            link_id = (frag_qs.get("linkID") or frag_qs.get("linkId") or [""])[0]
            if not link_id:
                frag_parts = re.split(r"[/?]", frag_path)
                candidate = frag_parts[-1] if frag_parts else ""
                if re.fullmatch(r"[a-zA-Z0-9_-]{4,64}", candidate or ""):
                    link_id = candidate
        if not link_id:
            match = re.search(r"linkID=([a-zA-Z0-9_-]{4,64})", compact, flags=re.I)
            if match:
                link_id = match.group(1)

        return (link_id or None), passwd, pdir_fid, []

    def _get_share_info(self, link_id: str, passwd: str = "", pdir_fid: str = "root", start_num: int = 1, end_num: int = 200) -> dict[str, Any] | None:
        payload = {
            "getOutLinkInfoReq": {
                "account": self._phone or "",
                "linkID": link_id,
                "passwd": passwd or "",
                "pCaID": pdir_fid or "root",
                "caSrt": 0,
                "coSrt": 0,
                "srtDr": 1,
                "bNum": start_num,
                "eNum": end_num,
            }
        }
        self._debug_log_json("share.request", payload)
        data = self._share_kd_post("/yun-share/richlifeApp/devapp/IOutLink/getOutLinkInfoV6", payload)
        self._debug_log_json("share.response", data)
        return data if isinstance(data, dict) else None

    def get_stoken(self, pwd_id: str, passcode: str = "") -> Dict:
        if not pwd_id:
            return {"status": 400, "message": "分享链接无效", "data": {}}
        try:
            info = self._get_share_info(pwd_id, passcode or "", "root", 1, 1)
        except Exception as exc:
            return {"status": 500, "message": str(exc), "data": {}}
        if not info:
            return {"status": 404, "message": "分享不存在或认证失败", "data": {}}
        stoken = json.dumps({"linkID": pwd_id, "passwd": passcode or ""}, ensure_ascii=False)
        return {"status": 200, "message": "success", "data": {"stoken": stoken}}

    def _parse_share_token(self, stoken: str) -> dict[str, Any]:
        raw = str(stoken or "").strip()
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {"passwd": raw}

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
        token = self._parse_share_token(stoken)
        passwd = str(token.get("passwd") or "")
        pdir = str(pdir_fid or "root")
        try:
            info = self._get_share_info(pwd_id, passwd, pdir, 1, 200)
        except Exception as exc:
            return {"code": 1, "message": str(exc), "data": {"list": []}}
        if not info:
            return {"code": 1, "message": "获取分享目录失败", "data": {"list": []}}

        data_list: list[dict[str, Any]] = []
        for folder in info.get("caLst") or []:
            fid = str(folder.get("catalogID") or folder.get("caID") or "")
            name = str(folder.get("catalogName") or folder.get("caName") or "")
            if not fid or not name:
                continue
            share_token = json.dumps(
                {
                    "path": str(folder.get("path") or ""),
                    "pid": str(pdir or "root"),
                    "dir": 1,
                    "name": name,
                },
                ensure_ascii=False,
            )
            data_list.append(
                {
                    "fid": fid,
                    "file_name": name,
                    "dir": True,
                    "size": 0,
                    "updated_at": self._parse_timestamp(
                        folder.get("udTime") or folder.get("updateTime") or folder.get("lastUpdateTime")
                    ),
                    "share_fid_token": share_token,
                }
            )
        for file_item in info.get("coLst") or []:
            fid = str(file_item.get("contentID") or file_item.get("coID") or "")
            name = str(file_item.get("contentName") or file_item.get("coName") or "")
            if not fid or not name:
                continue
            share_token = json.dumps(
                {
                    "path": str(file_item.get("path") or ""),
                    "pid": str(pdir or "root"),
                    "dir": 0,
                    "name": name,
                },
                ensure_ascii=False,
            )
            size = file_item.get("coSize") or file_item.get("contentSize") or file_item.get("size") or 0
            try:
                size = int(size)
            except Exception:
                size = 0
            data_list.append(
                {
                    "fid": fid,
                    "file_name": name,
                    "dir": False,
                    "size": size,
                    "updated_at": self._parse_timestamp(
                        file_item.get("udTime") or file_item.get("updateTime") or file_item.get("updatedAt")
                    ),
                    "share_fid_token": share_token,
                }
            )
        return {"code": 0, "message": "success", "data": {"list": data_list, "full_path": []}}
