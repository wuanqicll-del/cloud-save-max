"""Xunlei account state, profile and drive quota."""

import logging
from typing import Dict, Any

from .client import API_BASE, AUTH_BASE, XunleiClient

logger = logging.getLogger(__package__)


class XunleiAccount(XunleiClient):
    def init(self) -> Any:
        """初始化账户，验证 refresh_token 有效性"""
        if not self._refresh_token:
            logger.error("[Xunlei] 未配置 refresh_token")
            return False

        if not self._refresh_access_token():
            return False

        if not self._refresh_captcha_token():
            logger.warning("[Xunlei] captcha_token 获取失败，部分功能可能受限")

        self.is_active = True
        self.nickname = self._user_name or f"迅雷用户{self.index}"

        return {
            "user_id": self._user_id,
            "user_name": self._user_name,
            "nickname": self.nickname,
        }

    def get_account_info(self) -> Any:
        """获取账户信息"""
        return self.init()

    def _get_user_me(self) -> Dict[str, Any]:
        url = f"{AUTH_BASE}/v1/user/me"
        result = self._request("GET", url)
        if not isinstance(result, dict):
            return {}
        if self._has_error(result):
            return {}
        return result

    def _get_drive_about(self) -> Dict[str, Any]:
        url = f"{API_BASE}/drive/v1/about"
        result = self._request("GET", url)
        if not isinstance(result, dict):
            return {}
        if self._has_error(result):
            return {}
        return result

    def get_account_config(self) -> Dict[str, Any]:
        """获取迅雷账户配置/容量信息"""
        user_info: Dict[str, Any] = {}
        about_info: Dict[str, Any] = {}

        try:
            if self._ensure_tokens_valid():
                user_info = self._get_user_me() or {}
                about_info = self._get_drive_about() or {}
        except Exception:
            user_info = {}
            about_info = {}

        nickname = (
            user_info.get("name")
            or self._user_name
            or self.nickname
            or f"迅雷用户{self.index}"
        )
        if nickname:
            self.nickname = nickname

        username = (
            user_info.get("phone_number")
            or user_info.get("sub")
            or user_info.get("id")
            or self._user_id
            or nickname
        )

        quota = about_info.get("quota") if isinstance(about_info, dict) else None
        used_space = None
        total_space = None
        if isinstance(quota, dict):
            try:
                if quota.get("usage") is not None:
                    used_space = int(quota.get("usage") or 0)
            except Exception:
                used_space = None
            try:
                if quota.get("limit") is not None:
                    total_space = int(quota.get("limit") or 0)
            except Exception:
                total_space = None

        member_type = ""
        member_status: Dict[str, Any] = {}
        try:
            vip_info = user_info.get("vip_info") if isinstance(user_info, dict) else None
            vip_flag = False
            expire_time = ""
            level = ""
            if isinstance(vip_info, list) and vip_info:
                for it in vip_info:
                    if not isinstance(it, dict):
                        continue
                    if str(it.get("is_vip") or "") == "1":
                        vip_flag = True
                        expire_time = str(it.get("expire_time") or "")
                        level = str(it.get("level") or "")
                        break
            if vip_flag:
                member_type = "VIP"
                member_status = {"is_vip": True, "level": level or None, "expire_time": expire_time or None}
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
                "account_info": user_info or None,
                "member_info": {
                    "about": about_info or None,
                },
            },
        }
