"""Tianyi login state, verification challenges, account profile and daily rewards."""

import base64
import json
import logging
import time
from typing import Any, Dict, List, Optional

from app.extensions.adapters.drive_auth import DriveAuthRequired

from .client import Cloud189CaptchaRequired, Cloud189SecondValidRequired, Cloud189Client

logger = logging.getLogger(__package__)

_global_config_saver = None


def set_config_saver(config_path: Any):
    global _global_config_saver
    if callable(config_path):
        _global_config_saver = config_path


class Cloud189Account(Cloud189Client):
    def _mask_mobile(self, mobile: str) -> str:
        s = str(mobile or "").strip()
        if len(s) < 7:
            return s
        return f"{s[:3]}****{s[-4:]}"

    def _finalize_login(self) -> Any:
        info = self._get_logined_infos() or {}
        cookies = self._session.cookies.get_dict()
        sson = cookies.get("SSON") or ""
        if sson:
            self._cookie_kv["ssoncookie"] = sson
            self._cookie_kv["SSON"] = sson
            self._ssoncookie = sson
        for k in ("OPENINFO", "DEVICEID", "GUID", "LT", "JSESSIONID", "pageOp", "GRAYNUMBER"):
            v = cookies.get(k) or ""
            if v:
                self._cookie_kv[k] = v
        if sson:
            self._cookie_kv["cookiejar"] = self._export_cookiejar_b64()
            self.cookie = self._cookie_kv_to_str(self._cookie_kv)
            self._persist_cookie()
        self.is_active = True
        self.nickname = (info or {}).get("nickname") or self._account_name
        self._auth_state = None
        return info

    def submit_captcha(self, captcha_code: str) -> Any:
        if not self._auth_state or self._auth_state.get("method") != "captcha":
            raise RuntimeError("验证码会话已失效，请重新获取")
        login_params = dict(self._auth_state.get("context") or {})
        j = self._login_submit(self._user_name, self._password, captcha_code or "", login_params)
        if isinstance(j, dict) and int(j.get("result", 1)) == 0:
            to_url = j.get("toUrl") or ""
            if to_url:
                self._session.get(to_url, timeout=15)
            return self._finalize_login()
        if isinstance(j, dict) and int(j.get("result", 1)) in (-133, -134):
            result = int(j.get("result", 1))
            msg = j.get("msg") or "需要二次设备校验"
            ctx = dict(login_params)
            ctx["second_mode"] = "sms" if result == -133 else "psw"
            for k in ("mobile", "showName", "apToken", "isSystem", "romaSecondAuth"):
                if k in j:
                    ctx[k] = j.get(k)
            self._auth_state = {"method": "sms", "context": ctx}
            raise DriveAuthRequired(
                method="sms",
                message=msg,
                payload={
                    "mobile": self._mask_mobile(str(ctx.get("mobile") or "")),
                    "show_name": str(ctx.get("showName") or ""),
                    "second_mode": str(ctx.get("second_mode") or ""),
                },
                adapter=self,
            )
        msg = (j or {}).get("msg") if isinstance(j, dict) else ""
        raise RuntimeError(msg or "验证码校验失败")

    def send_sms(self) -> Dict[str, Any]:
        if not self._auth_state or self._auth_state.get("method") != "sms":
            raise RuntimeError("短信会话已失效，请重新获取")
        login_params = dict(self._auth_state.get("context") or {})
        if str(login_params.get("second_mode") or "").lower() != "sms":
            raise RuntimeError("当前账号未开启短信验证")
        mobile = str(login_params.get("mobile") or "")
        return self._second_valid_send_sms(login_params, mobile)

    def submit_sms(self, sms_code: str) -> Any:
        if not self._auth_state or self._auth_state.get("method") != "sms":
            raise RuntimeError("短信会话已失效，请重新获取")
        login_params = dict(self._auth_state.get("context") or {})
        if str(login_params.get("second_mode") or "").lower() != "sms":
            raise RuntimeError("当前账号未开启短信验证")
        mobile = str(login_params.get("mobile") or "")
        resp = self._second_valid_submit_sms(login_params, mobile, self._user_name, sms_code or "")
        if isinstance(resp, dict) and int(resp.get("result", 1)) == 0:
            to_url = resp.get("toUrl") or ""
            if to_url:
                self._session.get(to_url, timeout=15)
            return self._finalize_login()
        msg = (resp or {}).get("msg") if isinstance(resp, dict) else ""
        raise RuntimeError(msg or "短信校验失败")

    def _cookie_kv_to_str(self, kv: Dict[str, str]) -> str:
        preferred = ["name", "username", "password", "ssoncookie", "cookiejar", "debug", "protocol"]
        used = set()
        parts: List[str] = []
        for k in preferred:
            if k in kv and kv[k] != "":
                parts.append(f"{k}={kv[k]}")
                used.add(k)
        for k, v in kv.items():
            if k in used:
                continue
            if v == "":
                continue
            parts.append(f"{k}={v}")
        return ";".join(parts)

    def _export_cookiejar_b64(self) -> str:
        try:
            d = self._session.cookies.get_dict()
            raw = json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            return base64.urlsafe_b64encode(raw).decode("utf-8")
        except Exception:
            return ""

    def _import_cookiejar_b64(self, b64: str):
        if not b64:
            return
        try:
            raw = base64.urlsafe_b64decode(b64.encode("utf-8"))
            items = json.loads(raw.decode("utf-8"))
        except Exception:
            return
        if not isinstance(items, dict):
            return
        try:
            self._session.cookies.update({str(k): str(v) for k, v in items.items() if k and v})
        except Exception:
            pass

    def _persist_cookie(self):
        if callable(_global_config_saver):
            try:
                _global_config_saver(self.cookie)
            except Exception as e:
                logger.warning(f"[cloud189] persist cookie failed: {e}")

    def _apply_saved_cookies(self):
        reserved = {"name", "username", "userName", "password", "passWord", "ssoncookie", "cookiejar", "debug", "protocol"}
        cookiejar = (self._cookie_kv.get("cookiejar") or "").strip()
        if cookiejar:
            self._import_cookiejar_b64(cookiejar)

        for k, v in self._cookie_kv.items():
            if not k or k in reserved:
                continue
            if not v:
                continue
            try:
                self._session.cookies.set(k, v)
            except Exception:
                pass

        if self._ssoncookie:
            try:
                self._session.cookies.set("SSON", self._ssoncookie)
            except Exception:
                pass
        try:
            d = self._session.cookies.get_dict()
            cookie_str = "; ".join([f"{k}={v}" for k, v in d.items() if k and v])
            if cookie_str:
                self._session.headers["Cookie"] = cookie_str
        except Exception:
            pass

    def _check_cookie_login_ok(self) -> bool:
        url = f"{self.HOST_URL}/v2/getUserLevelInfo.action"
        resp = self._session.get(url, timeout=15)
        if resp.status_code != 200:
            return False
        text = resp.text or ""
        if "InvalidSessionKey" in text:
            return False
        return True

    def _login_by_cookie(self) -> bool:
        self._apply_saved_cookies()
        return self._check_cookie_login_ok()

    def _get_logined_infos(self) -> Optional[Dict[str, Any]]:
        url = f"{self.HOST_URL}/v2/getLoginedInfos.action"
        resp = self._session.get(url, timeout=15)
        if resp.status_code != 200:
            return None
        try:
            j = resp.json()
        except Exception:
            return None
        if not isinstance(j, dict) or "userId" not in j:
            return None
        return j

    def init(self) -> Any:
        if self._cookie_kv.get("cookiejar") or self._ssoncookie or self._cookie_kv.get("SSON") or self._cookie_kv.get("DEVICEID") or self._cookie_kv.get("OPENINFO"):
            try:
                if self._login_by_cookie():
                    info = self._get_logined_infos() or {}
                    self.is_active = True
                    self.nickname = info.get("nickname") or self._account_name
                    return info
            except Exception as e:
                logger.warning(f"[cloud189] cookie login failed: {e}")

        if not self._user_name or not self._password:
            return False

        try:
            self._login_by_username_password(self._user_name, self._password, "")
        except Cloud189CaptchaRequired as e:
            self._auth_state = {"method": "captcha", "context": dict(e.context or {})}
            raise DriveAuthRequired(
                method="captcha",
                message="cloud189 登录需要验证码",
                payload={"image_base64": base64.b64encode(e.image_bytes or b"").decode("utf-8")},
                adapter=self,
            )
        except Cloud189SecondValidRequired as e:
            ctx = dict(e.context or {})
            self._auth_state = {"method": "sms", "context": ctx}
            raise DriveAuthRequired(
                method="sms",
                message=str(e) or "需要二次设备校验",
                payload={
                    "mobile": self._mask_mobile(str(ctx.get("mobile") or "")),
                    "show_name": str(ctx.get("showName") or ""),
                    "second_mode": str(ctx.get("second_mode") or ""),
                },
                adapter=self,
            )

        return self._finalize_login()

    def _ensure_login(self):
        if getattr(self, "is_active", False):
            return
        self.init()
        if not getattr(self, "is_active", False):
            raise RuntimeError("未登录或 Cookie 无效")

    def _get_user_size_info(self) -> Dict[str, Any]:
        url = f"{self.HOST_URL}/api/portal/getUserSizeInfo.action"
        params = {
            "noCache": str(time.time()),
            "needClassification": "true",
        }
        j = self._request_json("GET", url, params=params, timeout=15)
        if not isinstance(j, dict):
            return {}
        if j.get("res_code", 1) != 0:
            return {}
        return j

    def get_account_config(self) -> Dict[str, Any]:
        """获取天翼云盘账户配置/容量信息"""
        size_info: Dict[str, Any] = {}
        account_info: Dict[str, Any] = {}

        try:
            self._ensure_login()
            account_info = self._get_logined_infos() or {}
            size_info = self._get_user_size_info() or {}
        except Exception as e:
            account_info = {}
            size_info = {}

        nickname = (
            account_info.get("nickname")
            or self._account_name
            or self.nickname
            or self._user_name
            or f"cloud189用户{self.index}"
        )
        if nickname:
            self.nickname = nickname

        username = size_info.get("account") or self._user_name or nickname

        cloud_capacity = size_info.get("cloudCapacityInfo") if isinstance(size_info, dict) else None

        return {
            "drive_type": self.DRIVE_TYPE,
            "drive_name": self.DRIVE_NAME,
            "nickname": nickname,
            "username": username,
            "used_space": int(cloud_capacity.get("usedSize", 0)) if isinstance(cloud_capacity, dict) else None,
            "total_space": int(cloud_capacity.get("totalSize", 0)) if isinstance(cloud_capacity, dict) else None,
            "member_type": "",
            "member_status": {},
            "raw": {
                "account_info": account_info or None,
                "member_info": size_info or None,
            },
        }

    def sign_in(self) -> Dict[str, Any]:
        self._ensure_login()
        url = "https://m.cloud.189.cn/mkt/userSign.action"
        headers = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36",
            "Referer": "https://m.cloud.189.cn/",
            "Accept": "application/json, text/plain, */*",
        }
        resp = self._request("GET", url, params={"noCache": str(time.time())}, headers=headers, timeout=20)
        try:
            data = resp.json()
        except Exception:
            raise RuntimeError((resp.text or "").strip()[:200] or "签到失败")
        if not isinstance(data, dict):
            raise RuntimeError("签到失败")
        is_sign = bool(data.get("isSign"))
        bonus = data.get("netdiskBonus")
        bonus_value = 0
        try:
            bonus_value = int(bonus) if bonus is not None else 0
        except Exception:
            bonus_value = 0
        message = "今日已签到" if is_sign else f"签到成功，获得 {bonus_value}M 空间"
        return {"supported": True, "ok": True, "message": message, "reward": bonus_value, "data": data}
