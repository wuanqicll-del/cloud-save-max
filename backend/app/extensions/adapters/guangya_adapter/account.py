"""Guangya session renewal, SMS challenges, account profile and quota."""
from __future__ import annotations

import re
from typing import Any, Dict

from app.extensions.adapters.drive_auth import DriveAuthRequired

from .responses import (
    _deep_get,
    _extract_message,
    _extract_data,
    _extract_items,
    _to_int,
    _clean_text,
    _is_success,
    _has_explicit_failure,
)
from .storage import GuangyaStorage


class GuangyaAccount(GuangyaStorage):
    def _sync_runtime_config(self) -> None:
        self.config["access_token"] = self._client.token
        self.config["refresh_token"] = self._client.refresh_token_value
        self.config["device_id"] = self._client.device_id
        self.cookie = self.serialize_config(self.config)

    def export_runtime_config(self) -> dict[str, Any]:
        self._sync_runtime_config()
        return dict(self.config)

    def _mask_mobile(self, mobile: str) -> str:
        digits = re.sub(r"\D+", "", mobile or "")
        if len(digits) < 7:
            return mobile
        return f"{digits[:3]}****{digits[-4:]}"

    def _ensure_login(self) -> None:
        if self.is_active and self._client.token:
            return
        info = self.init()
        if not info:
            raise RuntimeError("未登录或 Token 无效")

    def _try_user_info(self) -> dict[str, Any] | None:
        try:
            payload = self._client.user_info()
        except Exception as exc:
            return None
        if not _is_success(payload):
            return None
        data = _extract_data(payload)
        return data if isinstance(data, dict) else payload

    def _refresh_and_get_user_info(self) -> dict[str, Any] | None:
        if not self._client.refresh_token_value:
            return None
        try:
            refresh_payload = self._client.refresh_token()
            if not _is_success(refresh_payload) and not self._client.token:
                return None
        except Exception as exc:
            return None
        return self._try_user_info()

    def _validate_token_via_fs(self) -> bool:
        """`user_info` 当前可能不可用，回退到个人盘列表接口做轻量探活。"""
        if not self._client.token:
            return False
        try:
            payload = self._client.fs_files(parent_id=None, page=0, page_size=1)
        except Exception as exc:
            return False
        if _is_success(payload):
            return True
        if _has_explicit_failure(payload):
            return False
        data = _extract_data(payload)
        if isinstance(data, dict):
            if _extract_items(payload):
                return True
            if any(key in data for key in ("list", "items", "records", "rows", "fileList", "files", "page", "pageSize", "total", "hasMore")):
                return True
        if isinstance(data, list):
            return True
        return False

    def init(self) -> Any:
        # 匿名分享模式下不要探测用户态接口，避免公开预览场景被账号态失败干扰。
        if self.no_login:
            return False
        info = self._try_user_info()
        if info is None:
            info = self._refresh_and_get_user_info()
        if info:
            self.is_active = True
            self.nickname = _clean_text(_deep_get(info, "nickname", "nickName", "username", "phoneNumber")) or self._account_name
            self._sync_runtime_config()
            return info
        if self._validate_token_via_fs():
            self.is_active = True
            self.nickname = _clean_text(self.config.get("phone_number")) or self._account_name
            self._sync_runtime_config()
            return {"nickname": self.nickname, "phoneNumber": _clean_text(self.config.get("phone_number"))}
        phone_number = _clean_text(self.config.get("phone_number"))
        if not phone_number:
            return False
        init_result = self._client.login_sms_init(phone_number)
        captcha_token = _clean_text(_deep_get(init_result, "captcha_token", "captchaToken"))
        if not captcha_token:
            challenge_url = _clean_text(_deep_get(init_result, "url", "captcha_url"))
            detail = "需要先完成人机验证" + (f": {challenge_url}" if challenge_url else "")
            raise RuntimeError(detail)
        self._auth_state = {
            "method": "sms",
            "phone_number": phone_number,
            "captcha_token": captcha_token,
            "target": "ANY",
        }
        raise DriveAuthRequired(
            method="sms",
            message="光鸭云盘登录需要短信验证",
            payload={
                "mobile": self._mask_mobile(phone_number),
                "show_name": self._account_name,
            },
            adapter=self,
        )

    def send_sms(self) -> Dict[str, Any]:
        if not self._auth_state or self._auth_state.get("method") != "sms":
            raise RuntimeError("短信会话已失效，请重新检测账号")
        phone_number = _clean_text(self._auth_state.get("phone_number"))
        captcha_token = _clean_text(self._auth_state.get("captcha_token"))
        if not phone_number or not captcha_token:
            raise RuntimeError("短信会话缺少必要参数，请重新检测账号")
        payload = self._client.login_sms_send(phone_number, captcha_token, target=_clean_text(self._auth_state.get("target")) or "ANY")
        verification_id = _clean_text(_deep_get(payload, "verification_id", "verificationId"))
        if not verification_id:
            raise RuntimeError(_extract_message(payload, "发送短信验证码失败"))
        self._auth_state["verification_id"] = verification_id
        return payload

    def submit_sms(self, sms_code: str) -> Any:
        if not self._auth_state or self._auth_state.get("method") != "sms":
            raise RuntimeError("短信会话已失效，请重新检测账号")
        phone_number = _clean_text(self._auth_state.get("phone_number"))
        captcha_token = _clean_text(self._auth_state.get("captcha_token"))
        verification_id = _clean_text(self._auth_state.get("verification_id"))
        if not phone_number or not captcha_token or not verification_id:
            raise RuntimeError("短信会话不完整，请重新发送验证码")
        verify_payload = self._client.login_sms_verify(verification_id, _clean_text(sms_code))
        verification_token = _clean_text(_deep_get(verify_payload, "verification_token", "verificationToken"))
        if not verification_token:
            raise RuntimeError(_extract_message(verify_payload, "短信验证码校验失败"))
        signin_payload = self._client.login_sms_signin(_clean_text(sms_code), verification_token, phone_number, captcha_token)
        access_token = _clean_text(signin_payload.get("access_token"))
        if not access_token:
            raise RuntimeError(_extract_message(signin_payload, "光鸭云盘登录失败"))
        self._sync_runtime_config()
        info = self._try_user_info() or {"nickname": self._account_name, "phoneNumber": phone_number}
        self.is_active = True
        self.nickname = _clean_text(_deep_get(info, "nickname", "nickName", "username", "phoneNumber")) or self._account_name
        self._auth_state = None
        return info

    def get_account_info(self) -> Any:
        self._ensure_login()
        return self._try_user_info() or {"phoneNumber": _clean_text(self.config.get("phone_number"))}

    def get_account_config(self) -> Dict[str, Any]:
        self._ensure_login()
        info = self._try_user_info() or {"phoneNumber": _clean_text(self.config.get("phone_number"))}
        assets_payload: dict[str, Any] = {}
        assets_data: dict[str, Any] = {}
        try:
            assets_payload = self._client.get_assets()
            data = _extract_data(assets_payload)
            if isinstance(data, dict):
                assets_data = data
        except Exception:
            pass

        nickname = _clean_text(_deep_get(info, "nickname", "nickName", "username", "phoneNumber")) or self.nickname or self._account_name
        self.nickname = nickname
        username = _clean_text(_deep_get(info, "username", "phoneNumber", "phone", "mobile")) or _clean_text(self.config.get("phone_number")) or nickname
        used_space = None
        total_space = None
        try:
            if assets_data.get("usedSpaceSize") is not None:
                used_space = int(assets_data.get("usedSpaceSize") or 0)
        except Exception:
            used_space = None
        try:
            if assets_data.get("totalSpaceSize") is not None:
                total_space = int(assets_data.get("totalSpaceSize") or 0)
        except Exception:
            total_space = None

        member_type = ""
        if _to_int(assets_data.get("svipStatus"), 0) > 0:
            member_type = "SVIP"
        elif _to_int(assets_data.get("vipStatus"), 0) > 0:
            member_type = "VIP"

        member_status = {
            "vip_status": _to_int(assets_data.get("vipStatus"), 0),
            "svip_status": _to_int(assets_data.get("svipStatus"), 0),
            "vip_left_time": assets_data.get("vipLeftTime"),
            "vip_expire_time": assets_data.get("vipExpireTime"),
            "system_time": assets_data.get("systemTime"),
        }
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
                "account_info": info or None,
                "assets_info": assets_data or assets_payload or None,
            },
        }
