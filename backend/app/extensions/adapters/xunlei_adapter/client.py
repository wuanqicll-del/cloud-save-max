"""Xunlei HTTP requests, token lifecycle and item conversion."""

import json
import time
import logging
import threading
from typing import Dict
from datetime import datetime

import requests

from app.extensions.adapters.base_adapter import BaseCloudDriveAdapter

logger = logging.getLogger(__package__)

API_BASE = "https://api-pan.xunlei.com"
AUTH_BASE = "https://xluser-ssl.xunlei.com"

CLIENT_ID = "Xqp0kJBXWhwaTpB6"

XUNLEI_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
)

XUNLEI_HEADERS = {
    "Accept": "*/*",
    "Content-Type": "application/json",
    "Origin": "https://pan.xunlei.com",
    "Referer": "https://pan.xunlei.com/",
    "User-Agent": XUNLEI_UA,
    "x-client-id": CLIENT_ID,
}

# Device ID, captcha signature and timestamp must match.
DEVICE_ID = "925b7631473a13716b791d7f28289cad"
CAPTCHA_SIGN = "1.fe2108ad808a74c9ac0243309242726c"
CAPTCHA_TIMESTAMP = "1645241033384"

FILE_LIST_FILTERS = json.dumps({
    "phase": {"eq": "PHASE_TYPE_COMPLETE"},
    "trashed": {"eq": False},
})

ERROR_CODES = {
    "ALREADY_EXISTED": "文件已存在",
    "FORBIDDEN": "无权限操作",
    "NOT_FOUND": "资源不存在",
    "INVALID_ARGUMENT": "参数错误",
    "UNAUTHENTICATED": "认证失败，请重新登录",
    "PERMISSION_DENIED": "权限不足",
    "RESOURCE_EXHAUSTED": "配额已用尽",
    "SENSITIVE_RESOURCE": "该分享内容可能涉及违规信息，无法访问",
    "WRONG_PASS_CODE": "提取码错误",
}

_global_config_saver = None


def _config_saver_factory(config_path: str):
    """创建配置保存函数"""
    def save_config(new_refresh_token: str, account_name: str = None):
        """保存新的 refresh_token 到配置文件"""
        try:
            from quark_auto_save import Config
            config = Config.read_json(config_path)
            if not config:
                logger.warning("[Xunlei] 无法读取配置文件")
                return False

            accounts = config.get("accounts", [])
            updated = False
            current_time = time.time()
            for acc in accounts:
                if acc.get("drive_type") == "xunlei":
                    if account_name and acc.get("name") != account_name:
                        continue
                    acc["cookie"] = new_refresh_token
                    acc["_token_updated_at"] = current_time
                    updated = True
                    if account_name:
                        break

            if updated:
                Config.write_json(config_path, config)
                return True
            else:
                logger.warning("[Xunlei] 未找到需要更新的迅雷网盘账户")
                return False
        except Exception as e:
            logger.error(f"[Xunlei] 保存 refresh_token 失败: {e}")
            return False

    return save_config


def set_config_saver(config_path: str):
    """设置配置保存函数"""
    global _global_config_saver
    if callable(config_path):
        _global_config_saver = config_path
    else:
        _global_config_saver = _config_saver_factory(config_path)


class XunleiClient(BaseCloudDriveAdapter):
    def __init__(
        self,
        cookie: str = "",
        index: int = 0,
        config: dict | None = None,
        account_name: str = "",
        no_login: bool = False,
    ):
        super().__init__(cookie, index, config=config, no_login=no_login)
        self._session: requests.Session = requests.Session()
        self._session.headers.update(XUNLEI_HEADERS)

        # refresh_token 存储在 cookie 字段中
        self._refresh_token: str = str(self.config.get("refresh_token") or self.cookie or "").strip()

        # 账户名称（用于多账户配置保存）
        self._account_name: str = account_name

        # 双 Token
        self._access_token: str = ""
        self._access_token_expire: float = 0
        self._captcha_token: str = ""
        self._captcha_token_expire: float = 0

        # 设备 ID（使用固定值，与 captcha_sign 配套）
        self._device_id: str = DEVICE_ID

        # 用户信息
        self._user_id: str = ""
        self._user_name: str = ""

        # 线程锁
        self._token_lock = threading.Lock()

    def _refresh_access_token(self) -> bool:
        """刷新 access_token"""
        if not self._refresh_token:
            logger.error("[Xunlei] 没有 refresh_token，无法刷新")
            return False

        try:
            url = f"{AUTH_BASE}/v1/auth/token"
            data = {
                "client_id": CLIENT_ID,
                "grant_type": "refresh_token",
                "refresh_token": self._refresh_token,
            }
            # Token 刷新请求不需要 Authorization 和 captcha
            headers = {
                "Content-Type": "application/json",
                "User-Agent": XUNLEI_UA,
            }

            resp = requests.post(url, json=data, headers=headers, timeout=30)
            result = resp.json()

            if "access_token" not in result:
                error = result.get("error_description", result.get("error", "未知错误"))
                logger.error(f"[Xunlei] 刷新 access_token 失败: {error}")
                return False

            self._access_token = result["access_token"]
            self._access_token_expire = time.time() + int(result.get("expires_in", 7200)) - 120

            # 更新 refresh_token
            new_refresh = result.get("refresh_token", "")
            if new_refresh and new_refresh != self._refresh_token:
                self._refresh_token = new_refresh
                self._save_refresh_token()

            # 提取用户信息
            self._user_id = str(result.get("user_id", ""))
            self._user_name = result.get("user_name", "")

            # 更新 session headers
            self._session.headers["Authorization"] = f"Bearer {self._access_token}"
            self._session.headers["x-device-id"] = self._device_id

            return True

        except Exception as e:
            logger.error(f"[Xunlei] 刷新 access_token 异常: {e}")
            return False

    def _refresh_captcha_token(self) -> bool:
        """刷新 captcha_token"""
        try:
            url = f"{AUTH_BASE}/v1/shield/captcha/init"
            data = {
                "client_id": CLIENT_ID,
                "action": "get:/drive/v1/share",
                "device_id": self._device_id,
                "meta": {
                    "username": "",
                    "phone_number": "",
                    "email": "",
                    "package_name": "pan.xunlei.com",
                    "client_version": "1.45.0",
                    "captcha_sign": CAPTCHA_SIGN,
                    "timestamp": CAPTCHA_TIMESTAMP,
                    "user_id": self._user_id or "0",
                },
            }
            headers = {
                "Content-Type": "application/json",
                "User-Agent": XUNLEI_UA,
            }

            resp = requests.post(url, json=data, headers=headers, timeout=30)
            result = resp.json()

            if "captcha_token" not in result:
                error = result.get("error_description", result.get("error", "未知错误"))
                logger.error(f"[Xunlei] 获取 captcha_token 失败: {error}")
                return False

            self._captcha_token = result["captcha_token"]
            self._captcha_token_expire = time.time() + int(result.get("expires_in", 300)) - 10

            # 更新 session headers
            self._session.headers["x-captcha-token"] = self._captcha_token

            return True

        except Exception as e:
            logger.error(f"[Xunlei] 获取 captcha_token 异常: {e}")
            return False

    def _ensure_tokens_valid(self) -> bool:
        """确保双 Token 都有效"""
        access_ok = self._access_token and time.time() < self._access_token_expire
        captcha_ok = self._captcha_token and time.time() < self._captcha_token_expire

        if access_ok and captcha_ok:
            return True

        with self._token_lock:
            # 双重检查
            access_ok = self._access_token and time.time() < self._access_token_expire
            captcha_ok = self._captcha_token and time.time() < self._captcha_token_expire

            if not access_ok:
                if not self._refresh_access_token():
                    return False

            if not captcha_ok:
                if not self._refresh_captcha_token():
                    return False

        return True

    def _save_refresh_token(self):
        """保存新的 refresh_token 到配置文件"""
        global _global_config_saver
        if _global_config_saver:
            _global_config_saver(self._refresh_token, self._account_name)

    def _request(self, method: str, url: str, body: Dict = None, params: Dict = None) -> Dict:
        """发送 HTTP 请求并返回 JSON"""
        if not self._ensure_tokens_valid():
            return {"error": "TokenInvalid", "error_description": "Token 无效"}
        self._throttle_request()

        try:
            if method.upper() == "GET":
                resp = self._session.get(url, params=params, timeout=30)
            elif method.upper() == "PATCH":
                resp = self._session.patch(url, json=body, params=params, timeout=30)
            else:
                resp = self._session.post(url, json=body, params=params, timeout=30)

            return resp.json()

        except Exception as e:
            logger.error(f"[Xunlei] HTTP 请求失败: {e}")
            return {"error": "RequestError", "error_description": str(e)}

    def _get_error_message(self, result: Dict) -> str:
        """从响应中提取错误信息"""
        if "error_description" in result:
            return result["error_description"]
        if "error" in result:
            code = result["error"]
            return ERROR_CODES.get(code, code)
        if "share_status_text" in result:
            return result["share_status_text"]
        return "未知错误"

    def _has_error(self, result: Dict) -> bool:
        """检查响应是否包含错误"""
        return "error" in result or "error_code" in result

    def _convert_xunlei_item(self, item: Dict) -> Dict:
        """将迅雷文件项转换为统一格式"""
        is_folder = item.get("kind") == "drive#folder"
        file_id = item.get("id", "")
        size = int(item.get("size", 0) or 0)

        # 时间解析
        updated_at = 0
        time_str = item.get("modified_time") or item.get("created_time", "")
        if time_str:
            try:
                dt = datetime.fromisoformat(time_str.replace("Z", "+00:00"))
                updated_at = int(dt.timestamp() * 1000)
            except Exception:
                pass

        return {
            "fid": file_id,
            "file_name": item.get("name", ""),
            "file_type": 0 if is_folder else 1,
            "dir": is_folder,
            "size": size,
            "updated_at": updated_at,
            "share_fid_token": file_id,
        }
