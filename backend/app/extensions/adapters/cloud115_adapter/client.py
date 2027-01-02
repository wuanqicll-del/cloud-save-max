"""115 account session, response decoding and pagination safeguards."""

import logging
from typing import Dict, Any

import requests

from app.extensions.adapters.base_adapter import BaseCloudDriveAdapter

logger = logging.getLogger(__package__)


class Cloud115Client(BaseCloudDriveAdapter):
    PAGE_SIZE = 200

    API_URL = "https://webapi.115.com"
    WEB_URL = "https://115cdn.com"
    PASSPORTAPI_URL = "https://passportapi.115.com"
    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36"
    )

    WECHAT_UA = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/107.0.0.0 Safari/537.36 "
        "MicroMessenger/6.8.0(0x16080000) NetType/WIFI MiniProgramEnv/Mac "
        "MacWechat/WMPF MacWechat/3.8.9(0x13080910) XWEB/1227"
    )

    def __init__(
        self,
        cookie: str = "",
        index: int = 0,
        config: dict | None = None,
        account_name: str = "",
        no_login: bool = False,
    ):
        super().__init__(cookie, index, config=config, no_login=no_login)
        # 115 对请求频率更敏感，单独放慢节流区间以降低风控概率。
        self._rate_limit_min_interval = 0.25
        self._rate_limit_max_interval = 0.6

        # ---- 带用户 cookie 的 session（用于操作自己的网盘）----
        self.auth_session = requests.Session()
        self.auth_session.headers.update({
            "User-Agent": self.WECHAT_UA,
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": "https://115.com",
            "Referer": "https://115.com",
        })
        # 解析 cookie 字符串并设置到 session
        if cookie:
            for kv in cookie.split(";"):
                kv = kv.strip()
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    self.auth_session.cookies.set(k.strip(), v.strip())

    def _request(self, session: requests.Session, method: str, url: str, **kwargs):
        self._throttle_request()
        return session.request(method=method, url=url, **kwargs)

    def _safe_json(self, response) -> Dict:
        """安全解析 JSON 响应"""
        try:
            return response.json()
        except Exception as e:
            content = response.text[:200] if response.text else "(empty)"
            logger.warning(f"[115] JSON解析失败: {e}, 响应: {content}")
            return {
                "state": False,
                "code": getattr(response, "status_code", 500),
                "error": "响应解析失败，可能Cookie已失效或被限流",
            }

    @staticmethod
    def _next_offset(metadata, items, offset, seen_pages):
        # 115 may lower the requested limit or clamp an out-of-range offset to the last page.
        page = tuple((item.get('fid'), item.get('cid')) for item in items)
        if int(metadata.get('offset', offset)) != offset or page in seen_pages:
            raise RuntimeError('115 目录分页未前进')
        seen_pages.add(page)
        next_offset = offset + len(items)
        total = metadata.get('count')
        if total is not None:
            return next_offset if next_offset < int(total) else None
        if metadata.get('limit') and len(items) < int(metadata['limit']):
            return None
        return next_offset

    @staticmethod
    def _get_category(ico: str) -> str:
        """根据图标类型判断文件类别"""
        if not ico:
            return ""
        ico = ico.lower()
        categories = {
            "video": {"mp4", "mkv", "avi", "mov", "wmv", "flv", "rmvb", "ts"},
            "audio": {"mp3", "wav", "flac", "aac", "ogg"},
            "image": {"jpg", "jpeg", "png", "gif", "bmp", "webp"},
            "doc": {"doc", "docx", "pdf", "txt", "xls", "xlsx", "ppt", "pptx"},
            "archive": {"zip", "rar", "7z", "tar", "gz"},
        }
        for cat, exts in categories.items():
            if ico in exts:
                return cat
        return ""

    def init(self) -> Any:
        """初始化账户，验证 cookie"""
        account_info = self.get_account_info()
        if account_info:
            self.is_active = True
            self.nickname = account_info.get("user_name", f"115用户{self.index}")
            return account_info
        return False

    def get_account_info(self) -> Any:
        """获取账户信息"""
        try:
            resp = self._request(
                self.auth_session,
                "GET",
                f"{self.PASSPORTAPI_URL}/app/1.0/web/26.0/user/base_info?_t=", timeout=15
            )
            data = self._safe_json(resp)
            if data.get("state"):
                return data.get("data", {})
            return False
        except Exception as e:
            logger.error(f"[115] get_account_info error: {e}")
            return False

    def get_account_config(self) -> Dict[str, Any]:
        """获取115账户配置/容量信息"""
        account_info = self.get_account_info() or {}
        member_data = account_info if isinstance(account_info, dict) else None


        nickname = (
            member_data.get("user_name")
            or self.nickname
            or f"115用户{self.index}"
        )
        if nickname:
            self.nickname = nickname

        return {
            "drive_type": self.DRIVE_TYPE,
            "drive_name": self.DRIVE_NAME,
            "nickname": nickname,
            "username": nickname,
            "used_space": int(member_data.get("size_used_raw")) if isinstance(member_data, dict) else None,
            "total_space": int(member_data.get("size_total_raw")) if isinstance(member_data, dict) else None,
            "member_type": '',
            "member_status": {},
            "raw": {
                "account_info": account_info or None,
                "member_info": member_data,
            },
        }
