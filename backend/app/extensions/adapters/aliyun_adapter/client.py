"""Aliyun endpoints, token lifecycle and HTTP retry handling."""

import random
import time
import logging
import threading
from typing import Dict, Optional, Callable

import requests

from app.extensions.adapters.base_adapter import BaseCloudDriveAdapter

logger = logging.getLogger(__package__)

API_HOST = "https://api.aliyundrive.com"
AUTH_HOST = "https://auth.aliyundrive.com"
PASSPORT_HOST = "https://passport.aliyundrive.com"
OPEN_HOST = "https://open.alipan.com"

CLIENT_ID = "25dzX3vbYqktVxyX"

ALIYUN_UA = "AliApp(AYSD/5.8.0) com.alicloud.databox/37029260 Channel/36176927979800@rimet_android_5.8.0 language/zh-CN /Android Mobile/Xiaomi Redmi"

UNI_HEADERS = {
    "Referer": "https://aliyundrive.com",
    "User-Agent": ALIYUN_UA,
    "x-canary": "client=Android,app=adrive,version=v5.8.0",
    "Content-Type": "application/json",
}

V2_USER_GET = "/v2/user/get"
V2_FILE_LIST = "/v2/file/list"
ADRIVE_V3_FILE_LIST = "/adrive/v3/file/list"
V2_FILE_GET = "/v2/file/get"
V2_FILE_CREATE = "/v2/file/create"
V2_FILE_COPY = "/v2/file/copy"
V2_RECYCLEBIN_TRASH = "/v2/recyclebin/trash"
V3_FILE_UPDATE = "/v3/file/update"
V2_ACCOUNT_TOKEN = "/v2/account/token"
ADRIVE_V2_SHARE_LINK_GET_SHARE_BY_ANONYMOUS = "/adrive/v2/share_link/get_share_by_anonymous"
V2_SHARE_LINK_GET_SHARE_TOKEN = "/v2/share_link/get_share_token"
ADRIVE_V2_FILE_LIST_BY_SHARE = "/adrive/v2/file/list_by_share"
ADRIVE_V2_FILE_GET_BY_SHARE = "/adrive/v2/file/get_by_share"
ADRIVE_V2_BATCH = "/adrive/v2/batch"
ADRIVE_V1_FILE_GET_PATH = "/adrive/v1/file/get_path"

NEWLOGIN_QRCODE_GENERATE_DO = "/newlogin/qrcode/generate.do"
NEWLOGIN_QRCODE_QUERY_DO = "/newlogin/qrcode/query.do"


def _config_saver_factory(config_path: str):
    """创建配置保存函数"""
    def save_config(new_refresh_token: str, account_name: str = None):
        """保存新的 refresh_token 到配置文件"""
        try:
            from quark_auto_save import Config
            config = Config.read_json(config_path)
            if not config:
                logger.warning("[Aliyun] 无法读取配置文件")
                return False

            # 更新 accounts 中对应账户的 cookie (refresh_token)
            accounts = config.get("accounts", [])
            updated = False
            current_time = time.time()
            for acc in accounts:
                if acc.get("drive_type") == "aliyun":
                    # 如果指定了账户名，只更新匹配的账户
                    if account_name and acc.get("name") != account_name:
                        continue
                    acc["cookie"] = new_refresh_token
                    # 记录 token 更新时间戳，用于防止回滚
                    acc["_token_updated_at"] = current_time
                    updated = True
                    if account_name:
                        break

            if updated:
                Config.write_json(config_path, config)
                return True
            else:
                logger.warning("[Aliyun] 未找到需要更新的阿里云盘账户")
                return False
        except Exception as e:
            logger.error(f"[Aliyun] 保存 refresh_token 失败: {e}")
            return False

    return save_config


_global_config_saver: Optional[Callable] = None


class AliyunToken:
    """阿里云盘 Token 信息"""

    def __init__(self, token_data: Dict = None):
        if token_data is None:
            token_data = {}
        self.access_token: str = token_data.get("access_token", "")
        self.refresh_token: str = token_data.get("refresh_token", "")
        self.expires_in: int = int(token_data.get("expires_in", 0) or 0)
        self.token_type: str = token_data.get("token_type", "Bearer")
        self.user_id: str = str(token_data.get("user_id", ""))
        self.user_name: str = str(token_data.get("user_name", ""))
        self.nick_name: str = str(token_data.get("nick_name", ""))
        self.default_drive_id: str = str(token_data.get("default_drive_id", ""))
        self.default_sbox_drive_id: str = str(token_data.get("default_sbox_drive_id", ""))
        # 确保 expire_time 是数字类型
        expire_time = token_data.get("expire_time", 0)
        if isinstance(expire_time, str):
            try:
                expire_time = float(expire_time)
            except (ValueError, TypeError):
                expire_time = 0
        self.expire_time: float = float(expire_time) if expire_time else (time.time() + self.expires_in - 60)
        # 记录 token 更新时间戳，用于版本控制
        self.updated_at: float = time.time()

    @property
    def is_expired(self) -> bool:
        """检查 token 是否过期"""
        try:
            return time.time() >= float(self.expire_time)
        except (ValueError, TypeError):
            return True

    def to_dict(self) -> Dict:
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_in": self.expires_in,
            "token_type": self.token_type,
            "user_id": self.user_id,
            "user_name": self.user_name,
            "nick_name": self.nick_name,
            "default_drive_id": self.default_drive_id,
            "default_sbox_drive_id": self.default_sbox_drive_id,
            "expire_time": self.expire_time,
            "updated_at": self.updated_at,
        }


def set_config_saver(config_path: str):
    """设置配置保存函数"""
    global _global_config_saver
    if callable(config_path):
        _global_config_saver = config_path
    else:
        _global_config_saver = _config_saver_factory(config_path)


class AliyunClient(BaseCloudDriveAdapter):
    ERROR_CODES = {
        "ShareLinkTokenInvalid": "分享链接 Token 无效",
        "NotFound.ShareLink": "分享链接不存在或已过期",
        "ShareLink.Cancelled": "分享链接已取消",
        "ShareLink.Forbidden": "分享链接被禁止访问",
        "InvalidResource.SharePwd": "提取码错误",
        "ParamFlowException": "请求过于频繁，请稍后重试",
        "ForbiddenNoPermission.File": "没有文件操作权限",
        "AlreadyExist.File": "文件已存在",
        "NotFound.File": "文件不存在",
        "InvalidParameter": "参数错误",
        "AccessTokenInvalid": "访问令牌无效，请重新登录",
        "RefreshTokenExpired": "刷新令牌已过期，请重新登录",
        "UserDeviceOffline": "设备已离线",
    }

    def __init__(
        self,
        cookie: str = "",
        index: int = 0,
        config: dict | None = None,
        account_name: str | None = None,
        no_login: bool = False,
    ):
        """
        初始化阿里云盘适配器

        Args:
            cookie: refresh_token 字符串
            index: 账户索引
            account_name: 账户名称（用于 token 更新时定位账户）
        """
        super().__init__(cookie, index, config=config, no_login=no_login)
        self._session: requests.Session = requests.Session()
        self._session.headers.update(UNI_HEADERS)
        self._rate_limit_min_interval = 0.25
        self._rate_limit_max_interval = 0.45

        self._refresh_token: str = str(self.config.get("refresh_token") or self.cookie or "").strip()
        self._token: Optional[AliyunToken] = None
        self._account_name: str = account_name or ""
        self._token_lock = threading.Lock()

    def _get_error_message(self, code: str) -> str:
        """获取错误码对应的提示信息"""
        return self.ERROR_CODES.get(code, f"未知错误 ({code})")

    def _do_refresh_token(self) -> bool:
        """刷新 access_token"""
        with self._token_lock:
            if not self._refresh_token:
                logger.error("[Aliyun] 没有 refresh_token，无法刷新")
                return False

            try:
                # 使用 /v2/account/token 端点，与 aligo 保持一致
                url = f"{API_HOST}{V2_ACCOUNT_TOKEN}"
                data = {
                    "refresh_token": self._refresh_token,
                    "grant_type": "refresh_token",
                }

                resp = self._session.post(url, json=data, timeout=30)
                result = resp.json()

                if "access_token" not in result:
                    code = result.get("code", "Unknown")
                    message = result.get("message", "")
                    logger.error(f"[Aliyun] 刷新 token 失败: {code} - {message}")
                    return False

                # 更新 token
                self._token = AliyunToken(result)
                old_refresh_token = self._refresh_token
                self._refresh_token = self._token.refresh_token

                # 更新 session 的 Authorization header
                self._session.headers["Authorization"] = f"Bearer {self._token.access_token}"

                # 如果 refresh_token 变化了，保存到配置文件
                if old_refresh_token != self._refresh_token:
                    self._save_refresh_token()

                return True

            except Exception as e:
                logger.error(f"[Aliyun] 刷新 token 异常: {e}")
                return False

    def _save_refresh_token(self):
        """保存新的 refresh_token 到配置文件"""
        global _global_config_saver
        if _global_config_saver:
            _global_config_saver(self._refresh_token, self._account_name)

    def _ensure_token_valid(self) -> bool:
        """确保 token 有效"""
        if bool(getattr(self, "no_login", False)):
            return False
        if not self._token or self._token.is_expired:
            return self._do_refresh_token()
        return True

    def _request(
        self,
        method: str,
        path: str,
        host: str = API_HOST,
        body: Dict = None,
        headers: Dict = None,
        ignore_auth: bool = False,
        **kwargs,
    ) -> requests.Response:
        """发送 HTTP 请求"""
        if not ignore_auth:
            if not self._ensure_token_valid():
                raise Exception("Token 无效")
        url = f"{host}{path}"
        req_headers = dict(self._session.headers)
        if headers:
            req_headers.update(headers)

        if ignore_auth and "Authorization" in req_headers:
            del req_headers["Authorization"]

        last_resp: requests.Response | None = None
        for attempt in range(4):
            self._throttle_request()
            try:
                if method.upper() == "GET":
                    resp = self._session.get(url, headers=req_headers, params=body, timeout=30, **kwargs)
                else:
                    resp = self._session.post(url, headers=req_headers, json=body, timeout=30, **kwargs)
                last_resp = resp
            except Exception as e:
                last_resp = None
                if attempt >= 3:
                    logger.error(f"[Aliyun] HTTP 请求失败: {e}")
                    raise
                time.sleep(random.uniform(0.4, 0.9) * (2**attempt))
                continue

            if resp.status_code in (429, 503):
                if attempt >= 3:
                    return resp
                time.sleep(random.uniform(0.6, 1.4) * (2**attempt))
                continue

            try:
                data = resp.json()
            except Exception:
                return resp
            code = str((data or {}).get("code") or "").strip()
            if code in ("TooManyRequests", "BlockException", "ParamFlowException"):
                if attempt >= 3:
                    return resp
                time.sleep(random.uniform(0.6, 1.4) * (2**attempt))
                continue

            return resp

        if last_resp is None:
            raise Exception("Aliyun 请求失败")
        return last_resp

    def _check_response(self, resp: requests.Response) -> Dict:
        """检查响应并返回数据"""
        try:
            data = resp.json()
        except:
            data = {"code": "ParseError", "message": resp.text[:200]}

        if resp.status_code not in [200, 201, 202]:
            code = data.get("code", "Unknown")
            message = data.get("message", self._get_error_message(code))
            logger.error(f"[Aliyun] API 错误: {code} - {message}")

        return data

    def _parse_time(self, time_str: str) -> int:
        """解析时间字符串为时间戳"""
        if not time_str:
            return 0
        try:
            # 格式: 2024-01-01T12:00:00.000Z
            from datetime import datetime
            dt = datetime.fromisoformat(time_str.replace("Z", "+00:00"))
            return int(dt.timestamp() * 1000)
        except:
            return 0
