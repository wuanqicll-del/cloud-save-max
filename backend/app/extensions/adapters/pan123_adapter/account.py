"""123Pan authorization, saved configuration, account details and quota."""

import logging
from typing import Any, Dict, List

from .client import Pan123Client

logger = logging.getLogger(__package__)

_global_config_saver = None


def set_config_saver(config_path: Any):
    global _global_config_saver
    if callable(config_path):
        _global_config_saver = config_path


class Pan123Account(Pan123Client):
    def _save_cookie_string(self):
        global _global_config_saver
        if not _global_config_saver:
            return
        cookie_str = self._format_cookie_string()
        try:
            _global_config_saver(cookie_str, self._account_name)
        except Exception as e:
            logger.warning(f"[123pan] persist cookie to db failed: account={self._account_name} err={e}")

    def _format_cookie_string(self) -> str:
        parts: List[str] = []
        if self._account_name:
            parts.append(f"name={self._account_name}")
        if self._user_name:
            parts.append(f"username={self._user_name}")
        if self._password:
            parts.append(f"password={self._password}")
        if self._authorization:
            parts.append(f"authorization={self._authorization}")
        if self._protocol:
            parts.append(f"protocol={self._protocol}")
        if self._device_type:
            parts.append(f"deviceType={self._device_type}")
        if self._os_version:
            parts.append(f"osVersion={self._os_version}")
        if self._login_uuid:
            parts.append(f"loginUuid={self._login_uuid}")
        return ";".join(parts)

    def _set_authorization(self, authorization: str):
        self._authorization = authorization or ""
        self._session.headers["authorization"] = self._authorization
        self._session.headers["Authorization"] = self._authorization

    def _login(self) -> Dict:
        if not self._user_name or not self._password:
            logger.warning(f"[123pan] login skipped: missing username/password account={self._account_name}")
            return {"code": 401, "message": "用户名或密码为空", "data": None}
        payload = {"type": 1, "passport": self._user_name, "password": self._password}
        res = self._request("POST", "/b/api/user/sign_in", json_data=payload, timeout=30)
        if res.get("code") in (0, 200) and res.get("data", {}).get("token"):
            token = res["data"]["token"]
            self._set_authorization(f"Bearer {token}")
            self._save_cookie_string()
        else:
            logger.warning(f"[123pan] login failed: account={self._account_name} resp={self._summarize_response(res)}")
        return res

    def get_account_info(self) -> Any:
        res = self._request("GET", "/b/api/user/info", timeout=30)
        if res.get("code") in (401, 403):
            res = self._request("GET", "/api/user/info", timeout=30)
        if res.get("code") == 0 and isinstance(res.get("data"), dict):
            return res["data"]
        return False

    def get_account_config(self) -> Dict[str, Any]:
        """获取 123 网盘账户配置/容量信息"""
        account_info: Dict[str, Any] = {}
        try:
            if self._ensure_login():
                account_info = self.get_account_info() or {}
        except Exception:
            account_info = {}

        nickname = (
            account_info.get("Nickname")
            or account_info.get("NickName")
            or self.nickname
            or self._account_name
            or f"123pan用户{self.index}"
        )
        if nickname:
            self.nickname = nickname

        username = (
            account_info.get("Passport")
            or account_info.get("Mail")
            or self._user_name
            or nickname
        )

        used_space = None
        total_space = None
        try:
            if account_info.get("SpaceUsed") is not None:
                used_space = int(account_info.get("SpaceUsed") or 0)
        except Exception:
            used_space = None
        try:
            permanent = int(account_info.get("SpacePermanent") or 0)
            temp = int(account_info.get("SpaceTemp") or 0)
            if permanent or temp:
                total_space = permanent + temp
        except Exception:
            total_space = None

        member_type = ""
        member_status: Dict[str, Any] = {}
        try:
            is_vip = bool(account_info.get("Vip"))
            vip_level = account_info.get("VipLevel")
            vip_expire = account_info.get("VipExpire")
            if is_vip:
                member_type = "VIP"
                member_status = {
                    "is_vip": True,
                    "vip_level": vip_level,
                    "vip_expire": vip_expire,
                }
            else:
                member_status = {"is_vip": False}
        except Exception:
            member_type = ""
            member_status = {}

        return {
            "drive_type": self.DRIVE_TYPE,
            "drive_name": self.DRIVE_NAME,
            "nickname": nickname,
            "username": username,
            "used_space": used_space,
            "total_space": total_space,
            "member_type": member_type,
            "member_status": member_status,
            "raw": {
                "account_info": account_info or None,
                "member_info": account_info or None,
            },
        }

    def init(self) -> Any:
        info = None
        if self._authorization:
            info = self.get_account_info()
        if not info:
            login_res = self._login()
            if login_res.get("code") not in (0, 200):
                return False
            info = self.get_account_info()
        if info:
            self.is_active = True
            self.nickname = info.get("Nickname") or info.get("NickName") or self._account_name
            return info
        logger.warning(f"[123pan] init failed: account={self._account_name}")
        return False

    def _ensure_login(self) -> bool:
        if self.is_active and self._authorization:
            return True
        ok = bool(self.init())
        if not ok:
            logger.warning(f"[123pan] ensure_login failed: account={self._account_name}")
        return ok
