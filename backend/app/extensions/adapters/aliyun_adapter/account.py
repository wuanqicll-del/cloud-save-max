"""Aliyun QR login, account profile and drive capacity."""

import json
import logging
from typing import Dict, Any

import requests

from .client import (
    PASSPORT_HOST,
    NEWLOGIN_QRCODE_GENERATE_DO,
    NEWLOGIN_QRCODE_QUERY_DO,
    AliyunClient,
)

logger = logging.getLogger(__package__)


class AliyunAccount(AliyunClient):
    def init(self) -> Any:
        """初始化账户，验证 refresh_token 有效性"""
        if bool(getattr(self, "no_login", False)):
            return False
        if not self._refresh_token:
            logger.error("[Aliyun] 未配置 refresh_token")
            return False

        if self._do_refresh_token():
            self.is_active = True
            self.nickname = self._token.nick_name or f"阿里云盘用户{self.index}"
            return {
                "user_id": self._token.user_id,
                "user_name": self._token.user_name,
                "nickname": self.nickname,
                "default_drive_id": self._token.default_drive_id,
            }

        return False

    def get_account_info(self) -> Any:
        """获取账户信息"""
        return self.init()

    def _get_user_capacity_info(self) -> Dict[str, Any]:
        """获取阿里云盘容量信息"""
        resp = self._request("POST", "/adrive/v1/user/getUserCapacityInfo", body={})
        data = self._check_response(resp)
        if not isinstance(data, dict) or data.get("code"):
            return {}
        return data

    def get_account_config(self) -> Dict[str, Any]:
        """获取阿里云盘账户配置/容量信息"""
        nickname = ""
        username = ""
        capacity_info: Dict[str, Any] = {}

        try:
            if self._ensure_token_valid():
                if self._token:
                    nickname = self._token.nick_name or ""
                    username = self._token.user_name or self._token.user_id or ""
                capacity_info = self._get_user_capacity_info() or {}
        except Exception:
            capacity_info = {}

        if not nickname:
            nickname = self.nickname or f"阿里云盘用户{self.index}"
        self.nickname = nickname

        if not username:
            username = nickname

        drive_details = capacity_info.get("drive_capacity_details") if isinstance(capacity_info, dict) else None
        used_space = None
        total_space = None
        if isinstance(drive_details, dict):
            try:
                if drive_details.get("drive_used_size") is not None:
                    used_space = int(drive_details.get("drive_used_size") or 0)
            except Exception:
                used_space = None
            try:
                if drive_details.get("drive_total_size") is not None:
                    total_space = int(drive_details.get("drive_total_size") or 0)
            except Exception:
                total_space = None

        capacity_level = capacity_info.get("capacity_level_info") if isinstance(capacity_info, dict) else None
        member_type = capacity_level.get("capacity_type") if isinstance(capacity_level, dict) else ""
        member_status = capacity_info.get("user_capacity_limit_details") if isinstance(capacity_info, dict) else {}
        if not isinstance(member_status, dict):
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
                "account_info": self._token.to_dict() if self._token else None,
                "member_info": capacity_info or None,
            },
        }

    @staticmethod
    def generate_qrcode() -> Dict:
        """生成二维码登录信息"""
        try:
            from urllib.parse import quote

            # 获取二维码
            params = {
                "appName": "aliyun_drive",
                "fromSite": "52",
                "appEntrance": "web",
                "_csrf_token": "undefined",
                "umidToken": "undefined",
                "isMobile": "false",
                "lang": "zh_CN",
                "returnUrl": "",
                "hsiz": "1d3d3f3d3f3f",
                "bizParams": "",
                "navlanguage": "zh-CN",
                "navPlatform": "MacIntel",
            }

            url = f"{PASSPORT_HOST}{NEWLOGIN_QRCODE_GENERATE_DO}"
            resp = requests.get(url, params=params, timeout=30)
            data = resp.json()

            content = data.get("content", {})
            qr_data = content.get("data", {})

            # codeContent 是二维码的内容（一个 URL），需要用这个生成二维码图片
            code_content = qr_data.get("codeContent", "")

            # URL 编码 codeContent 以便作为参数传递给 QR 码生成服务
            encoded_content = quote(code_content, safe='') if code_content else ""

            return {
                "success": True,
                "data": {
                    "t": qr_data.get("t", ""),
                    "ck": qr_data.get("ck", ""),
                    "codeContent": code_content,
                    # 使用 QR 码生成服务生成图片 URL
                    "qrCodeUrl": f"https://api.qrserver.com/v1/create-qr-code/?size=200x200&data={encoded_content}" if encoded_content else "",
                },
            }
        except Exception as e:
            logger.error(f"[Aliyun] 生成二维码失败: {e}")
            return {"success": False, "message": str(e)}

    @staticmethod
    def query_qrcode_status(t: str, ck: str) -> Dict:
        """查询二维码扫描状态"""
        try:
            # 注意：query 接口需要使用 POST 方法，并且参数在 data 中
            params = {
                "appName": "aliyun_drive",
                "fromSite": "52",
                "appEntrance": "web",
                "_csrf_token": "undefined",
                "umidToken": "undefined",
                "isMobile": "false",
                "lang": "zh_CN",
                "returnUrl": "",
                "hsiz": "1d3d3f3d3f3f",
                "navlanguage": "zh-CN",
                "navPlatform": "MacIntel",
            }

            # POST 请求，t 和 ck 放在 data 中
            data = {
                "t": t,
                "ck": ck,
            }

            url = f"{PASSPORT_HOST}{NEWLOGIN_QRCODE_QUERY_DO}"
            resp = requests.post(url, params=params, data=data, timeout=30)
            result = resp.json()

            content = result.get("content", {})
            qr_data = content.get("data", {})

            qrCodeStatus = qr_data.get("qrCodeStatus", "")

            response = {
                "success": True,
                "data": {
                    "status": qrCodeStatus,
                    "message": {
                        "NEW": "等待扫码",
                        "SCANED": "已扫码，等待确认",
                        "CONFIRMED": "已确认",
                        "EXPIRED": "二维码已过期",
                        "CANCELED": "已取消",
                    }.get(qrCodeStatus, qrCodeStatus),
                },
            }

            # 如果已确认，获取 refresh_token
            if qrCodeStatus == "CONFIRMED":
                biz_ext = qr_data.get("bizExt", "")
                if biz_ext:
                    import base64
                    try:
                        # bizExt 是 base64 编码的，解码后是 gb18030 编码的 JSON
                        biz_data = json.loads(base64.b64decode(biz_ext).decode("gb18030"))
                        pds_login_result = biz_data.get("pds_login_result", {})
                        response["data"]["refresh_token"] = pds_login_result.get("refreshToken", "")
                        response["data"]["access_token"] = pds_login_result.get("accessToken", "")
                        response["data"]["user_name"] = pds_login_result.get("userName", "")
                        response["data"]["nick_name"] = pds_login_result.get("nickName", "")
                    except Exception as e:
                        logger.error(f"[Aliyun] 解析登录结果失败: {e}")

            return response
        except Exception as e:
            logger.error(f"[Aliyun] 查询二维码状态失败: {e}")
            return {"success": False, "message": str(e)}
