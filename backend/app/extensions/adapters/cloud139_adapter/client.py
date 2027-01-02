"""China Mobile request signing, account session and quota."""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import random
import re
import time
from datetime import datetime
from typing import Any, Dict
from urllib.parse import quote

import requests

from app.extensions.adapters.base_adapter import BaseCloudDriveAdapter

logger = logging.getLogger(__package__)


class Cloud139Client(BaseCloudDriveAdapter):
    BASE_URL = "https://yun.139.com"
    USER_NJS_URL = "https://user-njs.yun.139.com"
    SHARE_KD_NJS_URL = "https://share-kd-njs.yun.139.com"
    PERSONAL_KD_NJS_URL = "https://personal-kd-njs.yun.139.com"
    CATALOG_V1 = f"{BASE_URL}/orchestration/personalCloud/catalog/v1.0"
    SIGN_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    DEFAULT_HEADERS = {
        "Content-Type": "application/json",
        "x-yun-api-version": "v1",
        "x-yun-app-channel": "10000034",
        "x-yun-channel-source": "10000034",
        "x-yun-client-info": "||9|7.14.4|edge||||linux unknow||zh-CN|||",
        "x-yun-module-type": "100",
        "x-yun-svc-type": "1",
        "mcloud-channel": "1000101",
        "mcloud-version": "7.14.4",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Origin": "https://yun.139.com",
        "Referer": "https://yun.139.com/",
    }

    def __init__(
        self,
        cookie: str = "",
        index: int = 0,
        config: dict[str, Any] | None = None,
        account_name: str = "",
        no_login: bool = False,
    ):
        super().__init__(cookie, index, config=config, no_login=no_login)
        self._cfg = dict(self.config or {})
        self._authorization = str(self._cfg.get("authorization") or "").strip()
        self._cookie_value = str(self._cfg.get("cookie") or "").strip()
        self._phone = str(self._cfg.get("phone") or "").strip()
        self._account_name = account_name or f"cloud139用户{self.index}"
        self._debug = bool(self._cfg.get("debug"))
        self._user_cache: dict[str, Any] | None = None

        self._session = requests.Session()
        self._session.headers.update(dict(self.DEFAULT_HEADERS))
        self._apply_auth_headers()
        if self._debug:
            logger.setLevel(logging.DEBUG)

    @staticmethod
    def _md5(value: str) -> str:
        return hashlib.md5(value.encode("utf-8")).hexdigest()

    @classmethod
    def _random_str(cls, n: int = 16) -> str:
        return "".join(random.choice(cls.SIGN_CHARS) for _ in range(n))

    @staticmethod
    def _format_datetime_cst() -> str:
        cst = datetime.fromtimestamp(time.time() + 8 * 3600)
        return cst.strftime("%Y-%m-%d %H:%M:%S")

    def _get_new_sign_hash(self, body: dict[str, Any] | None, datetime_cst: str, random_str: str) -> str:
        raw = ""
        if body:
            raw = json.dumps(dict(body), ensure_ascii=False, separators=(",", ":"))
            raw = quote(raw, safe="")
            raw = "".join(sorted(raw))
        b64 = base64.b64encode(raw.encode("utf-8")).decode("utf-8")
        r = self._md5(b64)
        c = self._md5(f"{datetime_cst}:{random_str}")
        return self._md5(r + c).upper()

    def _compute_mcloud_sign(self, catalog_id: str) -> str:
        datetime_cst = self._format_datetime_cst()
        random_str = self._random_str(16)
        get_disk_body = {
            "catalogID": catalog_id or "/",
            "sortDirection": 1,
            "startNumber": 1,
            "endNumber": 100,
            "filterType": 0,
            "catalogSortType": 0,
            "contentSortType": 0,
            "commonAccountInfo": self._account_payload(),
        }
        sign_hash = self._get_new_sign_hash(get_disk_body, datetime_cst, random_str)
        return f"{datetime_cst},{random_str},{sign_hash}"

    def _normalize_basic_auth(self, value: str) -> str:
        raw = str(value or "").strip()
        if not raw:
            return ""
        return raw if re.match(r"^Basic\s+", raw, flags=re.I) else f"Basic {raw}"

    def _parse_phone_from_authorization(self, value: str) -> str:
        auth = self._normalize_basic_auth(value)
        if not auth:
            return ""
        try:
            raw = re.sub(r"^Basic\s+", "", auth, flags=re.I)
            padded = raw + ("=" * ((4 - len(raw) % 4) % 4))
            decoded = base64.b64decode(padded).decode("utf-8", errors="ignore")
            parts = decoded.split(":")
            if len(parts) >= 2 and re.fullmatch(r"1\d{10}", parts[1] or ""):
                return parts[1]
        except Exception:
            return ""
        return ""

    def _apply_auth_headers(self) -> None:
        auth = self._normalize_basic_auth(self._authorization)
        if auth:
            self._session.headers["Authorization"] = auth
            if not self._phone:
                self._phone = self._parse_phone_from_authorization(auth)
        elif self._cookie_value:
            self._session.headers["Cookie"] = self._cookie_value

    def _account_payload(self) -> dict[str, Any]:
        return {"account": self._phone or "", "accountType": 1}

    def _request_json(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        timeout: int | float = 20,
    ) -> Any:
        self._throttle_request()
        resp = self._session.request(
            method=method,
            url=url,
            headers=headers,
            params=params,
            json=json_body,
            timeout=timeout,
        )
        resp.raise_for_status()
        try:
            return resp.json()
        except Exception as exc:
            raise RuntimeError((resp.text or "").strip()[:300] or "响应解析失败") from exc

    def _debug_log_json(self, tag: str, payload: Any) -> None:
        if not self._debug:
            return
        try:
            text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        except Exception:
            text = str(payload)
        logger.warning("[cloud139][raw][%s] %s", tag, text[:12000])

    def _user_njs_post(self, path: str, body: dict[str, Any]) -> Any:
        headers = {
            "caller": "web",
            "x-m4c-caller": "PC",
            "x-m4c-src": "10002",
            "x-inner-ntwk": "2",
            "mcloud-route": "001",
            "mcloud-version": "7.17.2",
            "mcloud-channel": "1000101",
            "mcloud-client": "10701",
            "INNER-HCY-ROUTER-HTTPS": "1",
        }
        payload = self._request_json("POST", f"{self.USER_NJS_URL}{path}", headers=headers, json_body=body)
        code = str((payload or {}).get("code") or "")
        if code not in ("", "0", "0000"):
            raise RuntimeError((payload or {}).get("desc") or (payload or {}).get("message") or f"user-njs 错误: {code}")
        return (payload or {}).get("data") if isinstance(payload, dict) and "data" in payload else payload

    def _share_kd_post(self, path: str, body: dict[str, Any]) -> Any:
        headers = {
            "caller": "web",
            "x-m4c-caller": "PC",
            "mcloud-client": "10701",
            "mcloud-version": "7.17.2",
            "mcloud-channel": "1000101",
        }
        payload = self._request_json("POST", f"{self.SHARE_KD_NJS_URL}{path}", headers=headers, json_body=body)
        code = str((payload or {}).get("code") or "")
        if code not in ("", "0", "0000"):
            raise RuntimeError((payload or {}).get("desc") or (payload or {}).get("message") or f"share 接口错误: {code}")
        return (payload or {}).get("data") if isinstance(payload, dict) and "data" in payload else payload

    def _personal_kd_post(self, path: str, body: dict[str, Any], sign_catalog_id: str = "/") -> Any:
        headers = {
            "caller": "web",
            "mcloud-version": "7.17.2",
            "mcloud-channel": "1000101",
            "mcloud-client": "10701",
            "mcloud-route": "001",
            "mcloud-sign": self._compute_mcloud_sign(sign_catalog_id or "/"),
            "INNER-HCY-ROUTER-HTTPS": "1",
            "x-m4c-caller": "PC",
            "x-m4c-src": "10002",
            "x-inner-ntwk": "2",
            "x-yun-channel-source": "10000034",
            "x-huawei-channelSrc": "10000034",
            "x-yun-svc-type": "1",
            "x-SvcType": "1",
            "x-yun-module-type": "100",
            "x-yun-app-channel": "10000034",
            "x-yun-api-version": "v1",
            "x-yun-client-info": "||9|7.17.2|chrome|143.0.0.0|python-port||linux||zh-CN|||",
            "X-Deviceinfo": "||9|7.17.2|chrome|143.0.0.0|python-port||linux||zh-CN|||",
            "CMS-DEVICE": "default",
        }
        payload = self._request_json("POST", f"{self.PERSONAL_KD_NJS_URL}{path}", headers=headers, json_body=body)
        code = str((payload or {}).get("code") or "")
        success = bool((payload or {}).get("success"))
        if not success and code not in ("", "0", "0000"):
            raise RuntimeError((payload or {}).get("desc") or (payload or {}).get("message") or f"hcy 接口错误: {code}")
        return (payload or {}).get("data") if isinstance(payload, dict) and "data" in payload else payload

    def _get_user_info(self) -> dict[str, Any]:
        if self._user_cache is not None:
            return dict(self._user_cache)
        data = self._user_njs_post("/user/getUser", {})
        if not isinstance(data, dict):
            raise RuntimeError("获取 139 用户信息失败")
        self._user_cache = dict(data)
        return dict(data)

    def _get_disk_info(self) -> dict[str, Any]:
        user_info = self._get_user_info()
        user_domain_id = str(user_info.get("userDomainId") or "").strip()
        if not user_domain_id:
            return {}
        data = self._user_njs_post("/user/disk/getPersonalDiskInfo", {"userDomainId": user_domain_id})
        return data if isinstance(data, dict) else {}

    def init(self) -> Any:
        if not (self._authorization or self._cookie_value):
            return False
        try:
            info = self._get_user_info()
        except Exception as exc:
            logger.warning("[cloud139] init failed: %s", exc)
            self.is_active = False
            return False
        self.is_active = True
        self.nickname = str(info.get("nickName") or info.get("nickname") or self._phone or self._account_name)
        return info

    def get_account_config(self) -> Dict[str, Any]:
        try:
            info = self._get_user_info()
            disk_info = self._get_disk_info()
        except Exception:
            info = {}
            disk_info = {}
        total_mb = int(disk_info.get("diskSize") or 0) if str(disk_info.get("diskSize") or "").isdigit() else 0
        free_mb = int(disk_info.get("freeDiskSize") or 0) if str(disk_info.get("freeDiskSize") or "").isdigit() else 0
        mb = 1024 * 1024
        used_space = max(total_mb - free_mb, 0) * mb if total_mb else None
        total_space = total_mb * mb if total_mb else None
        nickname = str(info.get("nickName") or info.get("nickname") or self.nickname or self._phone or self._account_name)
        self.nickname = nickname
        return {
            "drive_type": self.DRIVE_TYPE,
            "drive_name": self.DRIVE_NAME,
            "nickname": nickname,
            "username": str(info.get("account") or self._phone or nickname),
            "used_space": used_space,
            "total_space": total_space,
            "raw": {
                "user_info": info or None,
                "disk_info": disk_info or None,
            },
        }

    def _parse_timestamp(self, value: Any) -> int:
        if value is None:
            return 0
        if isinstance(value, (int, float)):
            return int(value)
        text = str(value).strip()
        if not text:
            return 0
        if text.isdigit():
            if len(text) == 14:
                try:
                    return int(datetime.strptime(text, "%Y%m%d%H%M%S").timestamp())
                except Exception:
                    return 0
            if len(text) == 8:
                try:
                    return int(datetime.strptime(text, "%Y%m%d").timestamp())
                except Exception:
                    return 0
            return int(text)
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
            try:
                return int(datetime.strptime(text[:19], fmt).timestamp())
            except Exception:
                continue
        return 0
