"""Xunlei link parsing, share access and directory browsing."""

import re
import logging
from typing import Dict, List, Tuple, Optional, Any

from .client import API_BASE, ERROR_CODES, XunleiClient

logger = logging.getLogger(__package__)


class XunleiShares(XunleiClient):
    def extract_url(self, url: str) -> Tuple[Optional[str], str, Any, List]:
        """
        解析迅雷网盘分享链接

        支持格式:
            pass
        - https://pan.xunlei.com/s/{share_id}
        - https://pan.xunlei.com/s/{share_id}#/list/{folder_id}
        - https://pan.xunlei.com/s/{share_id}?pwd=xxxx
        """
        pwd_id = None
        passcode = ""
        pdir_fid = "0"
        paths = []

        # 提取分享 ID
        match_s = re.search(r"pan\.xunlei\.com/s/([a-zA-Z0-9_-]+)", url)
        if match_s:
            pwd_id = match_s.group(1)
            # 去除 query string
            if "?" in pwd_id:
                pwd_id = pwd_id.split("?")[0]
            if "#" in pwd_id:
                pwd_id = pwd_id.split("#")[0]

        # 提取提取码
        match_pwd = re.search(r"(?:pwd|password)=([a-zA-Z0-9]+)", url)
        if match_pwd:
            passcode = match_pwd.group(1)

        # 提取子目录 ID
        if "#/list/share/" in url:
            raw_fid = url.split("#/list/share/")[-1]
            match_fid = re.match(r"(\w+)", raw_fid)
            if match_fid:
                pdir_fid = match_fid.group(1)

        return pwd_id, passcode, pdir_fid, paths

    def get_stoken(self, pwd_id: str, passcode: str = "") -> Dict:
        """获取分享令牌"""
        try:
            params = {
                "share_id": pwd_id,
                "pass_code": passcode,
                "limit": 100,
                "pass_code_token": "",
                "page_token": "",
                "thumbnail_size": "SIZE_SMALL",
            }

            result = self._request("GET", f"{API_BASE}/drive/v1/share", params=params)

            if self._has_error(result):
                msg = self._get_error_message(result)
                return {"status": 400, "code": 1, "message": msg}

            # 检查分享状态
            share_status = result.get("share_status", "")
            if share_status and share_status != "OK":
                status_text = result.get("share_status_text", "")
                if share_status == "SENSITIVE_RESOURCE":
                    status_text = ERROR_CODES.get("SENSITIVE_RESOURCE")
                return {
                    "status": 400,
                    "code": 1,
                    "message": status_text or "分享已失效",
                }

            pass_code_token = result.get("pass_code_token", "")

            return {
                "status": 200,
                "code": 0,
                "data": {
                    "stoken": pass_code_token,
                    "share_id": pwd_id,
                    "share_info": result,
                },
                "message": "success",
            }
        except Exception as e:
            logger.error(f"[Xunlei] 获取分享令牌失败: {e}")
            return {"status": 500, "code": 1, "message": str(e)}

    def get_detail(
        self,
        pwd_id: str,
        stoken: str,
        pdir_fid: str,
        _fetch_share: int = 0,
        fetch_share_full_path: int = 0,
    ) -> Dict:
        """获取分享文件详情列表"""
        try:
            file_list = []
            page_token = ""

            while True:
                params = {
                    "share_id": pwd_id,
                    "pass_code_token": stoken,
                    "limit": 100,
                    "page_token": page_token,
                    "thumbnail_size": "SIZE_SMALL",
                }

                # 如果指定了子目录
                if pdir_fid and pdir_fid != "0":
                    params["parent_id"] = pdir_fid
                    url = f"{API_BASE}/drive/v1/share/detail"
                else:
                    url = f"{API_BASE}/drive/v1/share"

                result = self._request("GET", url, params=params)

                if self._has_error(result):
                    msg = self._get_error_message(result)
                    return {"code": 1, "message": msg, "data": {"list": []}}

                files = result.get("files", [])
                for item in files:
                    file_list.append(self._convert_xunlei_item(item))

                page_token = result.get("next_page_token", "")
                if not page_token:
                    break

            return {
                "code": 0,
                "message": "success",
                "data": {"list": file_list},
                "metadata": {"_total": len(file_list)},
            }

        except Exception as e:
            logger.error(f"[Xunlei] 获取分享详情失败: {e}")
            return {"code": 1, "message": str(e), "data": {"list": []}}
