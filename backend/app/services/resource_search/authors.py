from __future__ import annotations

import logging
import re
from typing import Any

import requests
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.drive_account import DriveAccount
from app.services.shares.settings import sharer_names


logger = logging.getLogger(__name__)


def extract_quark_url(url: str) -> tuple[str | None, str, str | None]:
    """解析夸克分享链接，提取 pwd_id、passcode 和分享者信息"""
    if not url:
        return None, "", None

    # 提取 pwd_id
    match_id = re.search(r"/s/(\w+)", url)
    pwd_id = match_id.group(1) if match_id else None

    # 提取 passcode
    match_pwd = re.search(r"pwd=(\w+)", url)
    passcode = match_pwd.group(1) if match_pwd else ""

    return pwd_id, passcode, None


def get_quark_share_author(shareurl: str) -> str | None:
    """获取夸克分享链接的分享者昵称"""
    try:
        pwd_id, passcode, _ = extract_quark_url(shareurl)
        if not pwd_id:
            return None

        # 获取夸克账号
        from app.db.session import get_db_session
        with get_db_session() as db:
            accounts = db.execute(
                select(DriveAccount).where(
                    DriveAccount.drive_type == "quark",
                    DriveAccount.enabled == True,
                    DriveAccount.runtime_status == "active"
                )
            ).scalars().all()

            if not accounts:
                return None

            # 使用第一个可用账号
            account = accounts[0]
            cookie = account.cookie or ""
            if not cookie:
                return None

            # 解析 cookie 获取移动端参数
            mparam = {}
            kps_match = re.search(r"(?<!\w)kps=([a-zA-Z0-9%+/=]+)[;&]?", cookie)
            sign_match = re.search(r"(?<!\w)sign=([a-zA-Z0-9%+/=]+)[;&]?", cookie)
            vcode_match = re.search(r"(?<!\w)vcode=([a-zA-Z0-9%+/=]+)[;&]?", cookie)
            if kps_match and sign_match and vcode_match:
                mparam = {
                    "kps": kps_match.group(1).replace("%25", "%"),
                    "sign": sign_match.group(1).replace("%25", "%"),
                    "vcode": vcode_match.group(1).replace("%25", "%"),
                }

            # 发送请求获取分享者信息
            base_url = "https://drive-pc.quark.cn"
            base_url_app = "https://drive-m.quark.cn"
            user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) quark-cloud-drive/3.14.2 Chrome/112.0.5615.165 Electron/24.1.3.8 Safari/537.36 Channel/pckk_other_ch"

            url = f"{base_url}/1/clouddrive/share/sharepage/token"
            querystring = {"pr": "ucpro", "fr": "pc"}
            payload = {"pwd_id": pwd_id, "passcode": passcode}

            headers = {
                "cookie": cookie,
                "content-type": "application/json",
                "user-agent": user_agent,
            }

            # 如果有移动端参数，使用移动端接口
            if mparam:
                url = url.replace(base_url, base_url_app)
                querystring.update({
                    "device_model": "M2011K2C",
                    "entry": "default_clouddrive",
                    "_t_group": "0%3A_s_vp%3A1",
                    "dmn": "Mi%2B11",
                    "fr": "android",
                    "pf": "3300",
                    "bi": "35937",
                    "ve": "7.4.5.680",
                    "ss": "411x875",
                    "mi": "M2011K2C",
                    "nt": "5",
                    "nw": "0",
                    "kt": "4",
                    "pr": "ucpro",
                    "sv": "release",
                    "dt": "phone",
                    "data_from": "ucapi",
                    "kps": mparam.get("kps"),
                    "sign": mparam.get("sign"),
                    "vcode": mparam.get("vcode"),
                    "app": "clouddrive",
                    "kkkk": "1",
                })
                del headers["cookie"]

            response = requests.post(url, json=payload, params=querystring, headers=headers, timeout=15)
            data = response.json()

            if data.get("status") == 200:
                author = data.get("data", {}).get("author")
                if author and isinstance(author, dict):
                    return (author.get("nick_name") or
                            author.get("nickname") or
                            author.get("user_name") or "").strip()

            return None

    except Exception as e:
        logger.warning(f"获取夸克分享者信息失败: {e}")
        return None


def filter_blocked_sharers(db: Session, suggestions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    blocked = sharer_names(db, "blocked_sharers")
    if not blocked:
        return suggestions
    return [item for item in suggestions if str(item.get("share_author_name") or "").strip() not in blocked]
