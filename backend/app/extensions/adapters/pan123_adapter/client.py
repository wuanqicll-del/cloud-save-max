"""123Pan web and mobile request handling and timestamp conversion."""

import logging
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
import os
from urllib.parse import urlparse

import requests

from app.extensions.adapters.base_adapter import BaseCloudDriveAdapter

logger = logging.getLogger(__package__)


class Pan123Client(BaseCloudDriveAdapter):
    DEFAULT_BASE_URL = "https://www.123pan.com"

    WEB_APP_VERSION = "3"
    WEB_USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    )

    ANDROID_APP_VERSION = "61"
    ANDROID_X_APP_VERSION = "2.4.0"
    ANDROID_DEVICE_BRAND = "Xiaomi"

    def __init__(
        self,
        cookie: str = "",
        index: int = 0,
        config: dict | None = None,
        account_name: str = "",
        no_login: bool = False,
    ):
        super().__init__(cookie, index, config=config, no_login=no_login)
        self._api_base = self.DEFAULT_BASE_URL
        self._share_base = self.DEFAULT_BASE_URL
        self._last_share_key = ""

        self._cookie_kv = {str(k): v for k, v in self.config.items()}
        self._user_name = self._cookie_kv.get("username") or self._cookie_kv.get("userName")
        self._password = self._cookie_kv.get("password") or self._cookie_kv.get("passWord")
        self._authorization = self._cookie_kv.get("authorization") or self._cookie_kv.get("Authorization") or ""
        self._protocol = (self._cookie_kv.get("protocol") or "web").lower()

        self._device_type = self._cookie_kv.get("deviceType") or self._cookie_kv.get("devicetype") or "M2007J20CI"
        self._os_version = self._cookie_kv.get("osVersion") or self._cookie_kv.get("osversion") or "Android_10"
        self._login_uuid = self._cookie_kv.get("loginUuid") or self._cookie_kv.get("loginuuid") or str(uuid.uuid4())
        self._account_name = (
            self._cookie_kv.get("name")
            or self._cookie_kv.get("account_name")
            or account_name
            or self._user_name
            or f"123pan用户{self.index}"
        )
        self._debug = (
            str(self._cookie_kv.get("debug", "")).strip().lower() in ("1", "true", "yes", "on")
            or os.environ.get("CLOUD_AUTO_SAVE_123PAN_DEBUG", "").strip() == "1"
        )

        self._session = requests.Session()
        self._session.headers.update(self._build_headers())
        if self._debug:
            logger.setLevel(logging.DEBUG)
        self._share_path_cache: Dict[str, List[Dict[str, str]]] = {}

    def _summarize_response(self, resp: Any) -> Dict[str, Any]:
        if not isinstance(resp, dict):
            return {"type": type(resp).__name__}
        if "code" in resp:
            code = resp.get("code")
            msg = resp.get("message")
            data = resp.get("data") or {}
        else:
            code = resp.get("info", {}).get("code")
            msg = resp.get("info", {}).get("message")
            data = resp.get("info", {}).get("data") or {}
        summary: Dict[str, Any] = {"code": code, "message": msg}
        if isinstance(data, dict):
            if "InfoList" in data and isinstance(data.get("InfoList"), list):
                summary["InfoList_len"] = len(data.get("InfoList") or [])
                summary["Next"] = data.get("Next")
            if "Info" in data and isinstance(data.get("Info"), dict):
                info = data.get("Info") or {}
                summary["Info_FileId"] = info.get("FileId")
                summary["Info_FileName"] = info.get("FileName")
                summary["Info_Type"] = info.get("Type")
        return summary

    def _parse_time_to_ts(self, v: Any) -> int:
        if not v:
            return 0
        if isinstance(v, (int, float)):
            if v > 10_000_000_000:
                return int(v / 1000)
            return int(v)
        if not isinstance(v, str):
            return 0
        s = v.strip()
        if not s:
            return 0
        try:
            if s.endswith("Z"):
                s = s[:-1] + "+00:00"
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None:
                return int(dt.timestamp())
            return int(dt.timestamp())
        except Exception:
            pass
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return int(datetime.strptime(s, fmt).timestamp())
            except Exception:
                continue
        return 0

    def _build_headers(self) -> Dict[str, str]:
        if self._protocol == "android":
            return {
                "content-type": "application/json",
                "authorization": self._authorization,
                "Authorization": self._authorization,
                "LoginUuid": self._login_uuid,
                "user-agent": f"123pan/v{self.ANDROID_X_APP_VERSION}({self._os_version};{self.ANDROID_DEVICE_BRAND})",
                "accept-encoding": "gzip",
                "osversion": self._os_version,
                "platform": "android",
                "devicetype": self._device_type,
                "devicename": self.ANDROID_DEVICE_BRAND,
                "host": urlparse(self._api_base).netloc,
                "app-version": self.ANDROID_APP_VERSION,
                "x-app-version": self.ANDROID_X_APP_VERSION,
            }
        return {
            "content-type": "application/json",
            "authorization": self._authorization,
            "Authorization": self._authorization,
            "LoginUuid": self._login_uuid,
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "App-Version": self.WEB_APP_VERSION,
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "Pragma": "no-cache",
            "Referer": f"{self._api_base}/",
            "User-Agent": self.WEB_USER_AGENT,
            "platform": "web",
        }

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_data: Any = None,
        base_url: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: int = 30,
    ) -> Dict:
        self._throttle_request()
        url = path
        if not url.startswith("http://") and not url.startswith("https://"):
            base = base_url or self._api_base
            url = f"{base}{path}"
        start = time.time()
        try:
            resp = self._session.request(
                method,
                url,
                params=params,
                json=json_data,
                headers=headers,
                timeout=timeout,
            )
            data = resp.json()
            if isinstance(data, dict) and "code" in data and data.get("code") not in (0, 200):
                logger.warning(f"[123pan] api nonzero: {method} {path} -> {self._summarize_response(data)}")
            return data
        except Exception as e:
            cost_ms = int((time.time() - start) * 1000)
            logger.warning(f"[123pan] api error: {method} {url} cost={cost_ms}ms err={e}")
            return {"code": 500, "message": f"请求失败: {e}", "data": None}

    def _share_request(self, method: str, path: str, *, params: Optional[Dict[str, Any]] = None) -> Dict:
        url = f"{self._share_base}{path}"
        headers = {
            "User-Agent": self.WEB_USER_AGENT,
            "Referer": f"{self._share_base}/s/{self._last_share_key or ''}",
        }
        start = time.time()
        try:
            resp = requests.request(method, url, params=params, headers=headers, timeout=30)
            data = resp.json()
            if isinstance(data, dict) and data.get("info", {}).get("code") not in (0, 200):
                logger.warning(f"[123pan] share nonzero: {method} {path} -> {self._summarize_response(data)}")
            return data
        except Exception as e:
            cost_ms = int((time.time() - start) * 1000)
            logger.warning(f"[123pan] share error: {method} {url} cost={cost_ms}ms err={e}")
            return {"info": {"code": 500, "message": f"请求失败: {e}", "data": None}}
