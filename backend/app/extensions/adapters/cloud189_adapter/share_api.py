"""Tianyi public share endpoints and their XML, JSON and web page responses."""

import logging
import re
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET

from .client import Cloud189Client

logger = logging.getLogger(__package__)


class Cloud189ShareAPI(Cloud189Client):
    def _tail(self, value: str, n: int = 6) -> str:
        s = str(value or "").strip()
        if not s:
            return ""
        return s[-n:] if len(s) > n else s

    def _mask_passcode(self, value: str) -> str:
        s = str(value or "").strip()
        if not s:
            return ""
        if len(s) <= 1:
            return "*"
        return f"{s[0]}***"

    def _snippet(self, text: str, n: int = 200) -> str:
        s = str(text or "").replace("\n", " ").replace("\r", " ").strip()
        if len(s) <= n:
            return s
        return s[:n]

    def _xml_text(self, node: Optional[ET.Element], path: str) -> str:
        if node is None:
            return ""
        found = node.find(path)
        if found is None or found.text is None:
            return ""
        return found.text.strip()

    def _get_share_info_by_code_v2(self, share_code: str) -> Optional[Dict[str, Any]]:
        url = f"{self.HOST_URL}/api/open/share/getShareInfoByCodeV2.action"
        resp = self._session.get(url, params={"noCache": str(time.time()), "shareCode": share_code}, timeout=15)
        if resp.status_code != 200:
            logger.warning(
                "[cloud189] getShareInfoByCodeV2 http_status=%s share=%s",
                int(resp.status_code),
                self._tail(share_code),
            )
            return None
        try:
            j = resp.json()
            if isinstance(j, dict):
                res_code = str(j.get("res_code") or j.get("resCode") or "").strip()
                res_msg = str(j.get("res_message") or j.get("resMessage") or "").strip()
                res_code = str(j.get("res_code") or j.get("resCode") or "").strip()
                ok = res_code in ("0", "") or j.get("res_code") == 0
                file_id = str(j.get("fileId") or "")
                share_mode = str(j.get("shareMode") or "3")
                if ok:
                    share_id = str(j.get("shareId") or "")
                    if not file_id:
                        logger.warning(
                            "[cloud189] getShareInfoByCodeV2 missing fields ok=%s share=%s res_code=%s res_msg=%s share_id=%s file_id=%s",
                            ok,
                            self._tail(share_code),
                            res_code,
                            res_msg,
                            self._tail(share_id),
                            self._tail(file_id),
                        )
                        return None
                    if not share_id:
                        logger.warning(
                            "[cloud189] getShareInfoByCodeV2 share_id_empty ok=%s share=%s res_code=%s res_msg=%s share_mode=%s file_id=%s",
                            ok,
                            self._tail(share_code),
                            res_code,
                            res_msg,
                            share_mode,
                            self._tail(file_id),
                        )
                    return {
                        "shareId": share_id,
                        "fileId": file_id,
                        "shareMode": share_mode,
                        "isFolder": bool(j.get("isFolder")),
                        "fileName": str(j.get("fileName") or ""),
                    }
                if file_id:
                    return {
                        "shareId": str(j.get("shareId") or ""),
                        "fileId": file_id,
                        "shareMode": share_mode,
                        "isFolder": bool(j.get("isFolder")),
                        "fileName": str(j.get("fileName") or ""),
                    }
                if res_code or res_msg:
                    logger.warning(
                        "[cloud189] getShareInfoByCodeV2 failed share=%s res_code=%s res_msg=%s body=%s",
                        self._tail(share_code),
                        res_code,
                        res_msg,
                        self._snippet(resp.text),
                    )
        except Exception:
            pass

        text = (resp.text or "").strip()
        if not text.startswith("<?xml"):
            logger.warning(
                "[cloud189] getShareInfoByCodeV2 unexpected_body share=%s body=%s",
                self._tail(share_code),
                self._snippet(text),
            )
            return None
        root = ET.fromstring(text)
        share_id = self._xml_text(root, "shareId")
        file_id = self._xml_text(root, "fileId")
        share_mode = self._xml_text(root, "shareMode")
        is_folder = self._xml_text(root, "isFolder").lower() == "true"
        file_name = self._xml_text(root, "fileName")
        if not share_id or not file_id:
            logger.warning(
                "[cloud189] getShareInfoByCodeV2 xml_missing_fields share=%s share_id=%s file_id=%s share_mode=%s",
                self._tail(share_code),
                self._tail(share_id),
                self._tail(file_id),
                share_mode,
            )
            return None
        return {
            "shareId": share_id,
            "fileId": file_id,
            "shareMode": share_mode or "3",
            "isFolder": is_folder,
            "fileName": file_name,
        }

    def _check_access_code(self, share_code: str, access_code: str) -> Optional[str]:
        if not share_code or not access_code:
            return None
        url = f"{self.HOST_URL}/api/open/share/checkAccessCode.action"
        resp = self._session.get(
            url,
            params={
                "noCache": str(time.time()),
                "shareCode": str(share_code),
                "accessCode": str(access_code),
                "uuid": str(uuid.uuid4()),
            },
            timeout=15,
        )
        if resp.status_code != 200:
            logger.warning(
                "[cloud189] checkAccessCode http_status=%s share=%s",
                int(resp.status_code),
                self._tail(share_code),
            )
            return None
        try:
            j = resp.json()
        except Exception:
            logger.warning(
                "[cloud189] checkAccessCode invalid_json share=%s body=%s",
                self._tail(share_code),
                self._snippet(resp.text),
            )
            return None
        if not isinstance(j, dict):
            return None
        res_code = str(j.get("res_code") or j.get("resCode") or "").strip()
        res_msg = str(j.get("res_message") or j.get("resMessage") or "").strip()
        share_id = str(j.get("shareId") or "").strip()
        if not share_id:
            logger.warning(
                "[cloud189] checkAccessCode failed share=%s res_code=%s res_msg=%s passcode=%s body=%s",
                self._tail(share_code),
                res_code,
                res_msg,
                self._mask_passcode(access_code),
                self._snippet(resp.text),
            )
        return share_id or None

    def _list_share_dir_by_code_v2(
        self, meta: Dict[str, Any], file_id: str, access_code: str, *, is_folder: bool = True
    ) -> List[Dict[str, Any]]:
        url = f"{self.HOST_URL}/api/open/share/listShareDir.action"
        params: Dict[str, Any] = {
            "noCache": str(time.time()),
            "pageNum": 1,
            "pageSize": 60,
            "fileId": str(file_id),
            "shareDirFileId": str(file_id),
            "isFolder": "true" if is_folder else "false",
            "shareId": str(meta.get("shareId") or ""),
            "shareMode": str(meta.get("shareMode") or "3"),
            "iconOption": 5,
            "orderBy": "lastOpTime",
            "descending": "true",
            "accessCode": access_code or "",
        }
        merged: List[Dict[str, Any]] = []
        page = 1
        while True:
            params["pageNum"] = page
            resp = self._request("GET", url, params=params, timeout=15)
            try:
                j = resp.json()
                if isinstance(j, dict) and int(j.get("res_code", 1)) != 0:
                    logger.warning(
                        "[cloud189] listShareDir failed share_id=%s file_id=%s share_mode=%s res_code=%s res_msg=%s passcode=%s",
                        self._tail(str(meta.get("shareId") or "")),
                        self._tail(str(file_id)),
                        str(meta.get("shareMode") or ""),
                        str(j.get("res_code") or ""),
                        str(j.get("res_message") or ""),
                        self._mask_passcode(access_code),
                    )
                    raise RuntimeError(j.get("res_message") or "解析分享失败")
                ao = j.get("fileListAO") if isinstance(j, dict) else None
                if not isinstance(ao, dict):
                    break
                total = int(ao.get("count") or 0)
                folder_list = ao.get("folderList") or []
                file_list = ao.get("fileList") or []
                batch: List[Dict[str, Any]] = []
                if isinstance(folder_list, list):
                    for it in folder_list:
                        if not isinstance(it, dict):
                            continue
                        batch.append(
                            {
                                "id": str(it.get("id") or ""),
                                "parentId": str(it.get("parentId") or ""),
                                "name": str(it.get("name") or ""),
                                "createDate": it.get("createDate"),
                                "lastOpTime": it.get("lastOpTime"),
                                "size": 0,
                                "isFolder": True,
                            }
                        )
                if isinstance(file_list, list):
                    for it in file_list:
                        if not isinstance(it, dict):
                            continue
                        batch.append(
                            {
                                "id": str(it.get("id") or ""),
                                "parentId": str(it.get("parentId") or ""),
                                "name": str(it.get("name") or ""),
                                "createDate": it.get("createDate"),
                                "lastOpTime": it.get("lastOpTime"),
                                "size": it.get("size") or 0,
                                "isFolder": False,
                            }
                        )
                merged.extend(batch)
                if total and page * 60 >= total:
                    break
                if not batch:
                    break
            except Exception:
                text = (resp.text or "").strip()
                if not text.startswith("<?xml"):
                    logger.warning(
                        "[cloud189] listShareDir unexpected_body share_id=%s file_id=%s share_mode=%s body=%s",
                        self._tail(str(meta.get("shareId") or "")),
                        self._tail(str(file_id)),
                        str(meta.get("shareMode") or ""),
                        self._snippet(text),
                    )
                    raise RuntimeError("解析分享失败")
                root = ET.fromstring(text)
                file_list_node = root.find("fileList")
                if file_list_node is None:
                    break
                count_text = self._xml_text(file_list_node, "count")
                try:
                    total = int(count_text) if count_text else 0
                except Exception:
                    total = 0
                batch = []
                for child in list(file_list_node):
                    if child.tag not in ("folder", "file"):
                        continue
                    item = {
                        "id": self._xml_text(child, "id"),
                        "parentId": self._xml_text(child, "parentId"),
                        "name": self._xml_text(child, "name"),
                        "createDate": self._xml_text(child, "createDate"),
                        "lastOpTime": self._xml_text(child, "lastOpTime"),
                        "size": self._xml_text(child, "size"),
                        "isFolder": child.tag == "folder",
                    }
                    batch.append(item)
                merged.extend(batch)
                if total and page * 60 >= total:
                    break
                if not batch:
                    break
            page += 1
            if page > 200:
                break
            time.sleep(0.2)
        return merged

    def _fetch_share_page(self, code: str) -> str:
        url = f"{self.HOST_URL}/web/share"
        return self._request_text("GET", url, params={"code": code}, timeout=15, allow_redirects=True)

    def _parse_share_page(self, html: str) -> Dict[str, str]:
        if "您访问的页面地址有误" in html:
            return {"invalid": "1"}
        if "window.fileName" in html:
            m = re.search(r'class="shareId" value="(\w+?)"', html)
            share_id = m.group(1) if m else ""
            return {"is_file": "1", "shareId": share_id}
        m = re.search(r"_shareId = '(\w+?)';", html)
        share_id = m.group(1) if m else ""
        m = re.search(r"_verifyCode = '(\w+?)';", html)
        verify_code = m.group(1) if m else ""
        return {"is_file": "0", "shareId": share_id, "verifyCode": verify_code}

    def _verify_share_file(self, share_id: str, access_code: str) -> bool:
        url = f"{self.HOST_URL}/shareFileVerifyPass.action"
        params = {"fileVO.id": share_id, "accessCode": access_code or ""}
        resp = self._session.get(url, params=params, timeout=15)
        if resp.status_code != 200:
            return False
        try:
            j = resp.json()
        except Exception:
            return False
        return isinstance(j, dict) and bool(j)

    def _verify_share_folder(self, share_id: str, verify_code: str, access_code: str) -> Tuple[bool, bool]:
        url = f"{self.HOST_URL}/v2/listShareDir.action"
        params = {
            "shareId": share_id,
            "verifyCode": verify_code,
            "accessCode": access_code or "undefined",
            "orderBy": 1,
            "order": "ASC",
            "pageNum": 1,
            "pageSize": 1,
        }
        resp = self._session.get(url, params=params, timeout=15)
        if resp.status_code != 200:
            return False, False
        try:
            j = resp.json()
        except Exception:
            return False, False
        if isinstance(j, dict) and "errorVO" in j:
            return False, True
        return True, False

    def _get_share_file_info(self, share_id: str, access_code: str) -> Optional[Dict[str, Any]]:
        url = f"{self.HOST_URL}/shareFileVerifyPass.action"
        params = {"fileVO.id": share_id, "accessCode": access_code or ""}
        resp = self._session.get(url, params=params, timeout=15)
        if resp.status_code != 200:
            return None
        try:
            j = resp.json()
        except Exception:
            return None
        if not isinstance(j, dict) or not j:
            return None
        return j

    def _list_share_dir(
        self,
        share_id: str,
        verify_code: str,
        access_code: str,
        parent_id: str,
    ) -> List[Dict[str, Any]]:
        url = f"{self.HOST_URL}/v2/listShareDir.action"
        merged: List[Dict[str, Any]] = []
        page = 1
        while True:
            params: Dict[str, Any] = {
                "shareId": share_id,
                "verifyCode": verify_code,
                "accessCode": access_code or "undefined",
                "orderBy": 1,
                "order": "ASC",
                "pageNum": page,
                "pageSize": 60,
            }
            if parent_id not in ("0", "", None):
                params["fileId"] = parent_id
            j = self._request_json("GET", url, params=params, timeout=15)
            if isinstance(j, dict) and "errorVO" in j:
                raise RuntimeError("提取码错误或资源不可访问")
            data = (j or {}).get("data") if isinstance(j, dict) else None
            if not isinstance(data, list):
                data = []
            merged.extend(data)
            record_count = (j or {}).get("recordCount") if isinstance(j, dict) else None
            page_size = (j or {}).get("pageSize") if isinstance(j, dict) else None
            page_num = (j or {}).get("pageNum") if isinstance(j, dict) else None
            if isinstance(record_count, int) and isinstance(page_size, int) and isinstance(page_num, int):
                if record_count <= page_size * page_num:
                    break
            if not data:
                break
            page += 1
            if page > 100:
                break
        return merged
