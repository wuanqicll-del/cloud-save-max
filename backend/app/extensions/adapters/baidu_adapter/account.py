"""Baidu identity, membership, quota and daily rewards."""

import json
import logging
from typing import Dict, Any

import requests

from .client import PAN_BAIDU_COM, _calu_md5, _now_timestamp, BaiduClient

logger = logging.getLogger(__package__)


class BaiduAccount(BaiduClient):
    def _get_user_info_from_tieba(self) -> Dict:
        """通过贴吧 API 获取用户信息"""
        bduss = self._bduss
        timestamp = str(_now_timestamp())

        # 构建请求数据
        data = {
            "bdusstoken": bduss + "|null",
            "channel_id": "",
            "channel_uid": "",
            "stErrorNums": "0",
            "subapp_type": "mini",
            "timestamp": timestamp + "922",
            "_client_type": "2",
            "_client_version": "7.0.0.0",
            "_phone_imei": "352136052843838",
            "from": "mini_ad_wandoujia",
            "model": "MI 9",
        }

        # 计算 cuid
        cuid_str = bduss + "_" + data["_client_version"] + "_" + data["_phone_imei"] + "_" + data["from"]
        data["cuid"] = _calu_md5(cuid_str).upper() + "|" + data["_phone_imei"][::-1]

        # 计算 sign
        sign_str = "".join([k + "=" + data[k] for k in sorted(data.keys())]) + "tiebaclient!!!"
        data["sign"] = _calu_md5(sign_str).upper()

        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Cookie": "ka=open",
            "net": "1",
            "User-Agent": "bdtb for Android 6.9.2.1",
            "client_logid": timestamp + "416",
            "Connection": "Keep-Alive",
        }

        try:
            resp = requests.post(
                "http://tieba.baidu.com/c/s/login",
                headers=headers,
                data=data,
                timeout=15,
            )
            return resp.json()
        except Exception as e:
            logger.error(f"[Baidu] 获取用户信息失败: {e}")
            return {}

    def init(self) -> Any:
        """初始化账户，验证 cookie 有效性"""
        if not self._session:
            logger.error("[Baidu] Session 未初始化，请检查Cookie格式")
            return False

        if not self._bduss:
            logger.error("[Baidu] Cookie 中缺少 BDUSS")
            return False

        try:
            info = self._get_user_info_from_tieba()
            if info.get("user"):
                self.is_active = True
                user_id = info["user"].get("id")
                user_name = info["user"].get("name", "")
                self._user_id = int(user_id) if user_id else None
                self.nickname = user_name or f"百度用户{self.index}"
                return {
                    "user_id": self._user_id,
                    "user_name": user_name,
                    "nickname": self.nickname,
                }
        except Exception as e:
            logger.error(f"[Baidu] 初始化失败: {e}")

        return False

    def get_account_info(self) -> Any:
        """获取账户信息"""
        url = PAN_BAIDU_COM + "/rest/2.0/membership/user/info"
        querystring = {"method": "query", "clienttype": "0", "web": "1"}
        resp = self._request("POST", url, params=querystring)
        return resp.json()

    def _get_member_info(self) -> Dict[str, Any]:
        url = PAN_BAIDU_COM + f"/api/quota"
        querystring = {
            "clienttype": "0",
            "app_id": "250528",
            "web": "1",
            "dp-logid": "20218400174358800079",
        }
        resp = self._request("POST", url, params=querystring)
        return resp.json()

    def get_account_config(self) -> Dict[str, Any]:
        """获取百度账户配置/容量信息"""
        account_info = self.get_account_info() or {}
        member_info = self._get_member_info()
        member_data = member_info if isinstance(member_info, dict) else None

        nickname = (
            account_info.get("user_info", {}).get("username")
            or self.nickname
            or f"百度用户{self.index}"
        )
        if nickname:
            self.nickname = nickname

        return {
            "drive_type": self.DRIVE_TYPE,
            "drive_name": self.DRIVE_NAME,
            "nickname": nickname,
            "username": nickname,
            "used_space": member_data.get("used") if isinstance(member_data, dict) else None,
            "total_space": member_data.get("total") if isinstance(member_data, dict) else None,
            "member_type": '',
            "member_status": {},
            "raw": {
                "account_info": account_info or None,
                "member_info": member_data,
            },
        }

    def sign_in(self) -> Dict[str, Any]:
        if not self._session:
            raise RuntimeError("Session 未初始化，请检查 Cookie")

        headers = {
            "Connection": "keep-alive",
            "Accept": "application/json, text/plain, */*",
            "User-Agent": (
                "Mozilla/5.0 (Linux; Android 11; Pixel 5) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/90.0.4430.91 "
                "Mobile Safari/537.36"
            ),
            "X-Requested-With": "XMLHttpRequest",
            "Referer": "https://pan.baidu.com/wap/svip/growth/task",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }

        total_points = 0
        parts: list[str] = []
        raw: dict[str, Any] = {}

        def _read_json(resp: requests.Response) -> dict[str, Any]:
            try:
                j = resp.json()
                return j if isinstance(j, dict) else {}
            except Exception:
                text = (resp.text or "").strip()
                if not text:
                    return {}
                try:
                    j = json.loads(text)
                    return j if isinstance(j, dict) else {}
                except Exception:
                    return {"_raw_text": text[:2000]}

        def _extract_points(payload: dict[str, Any]) -> int:
            v = payload.get("points")
            try:
                return int(v) if v is not None else 0
            except Exception:
                return 0

        signin_url = f"{PAN_BAIDU_COM}/rest/2.0/membership/level"
        signin_params = {"app_id": "250528", "web": "5", "method": "signin"}
        resp = self._session.get(signin_url, params=signin_params, headers=headers, timeout=20)
        resp.raise_for_status()
        signin_data = _read_json(resp)
        raw["signin"] = signin_data
        errno = signin_data.get("errno") or signin_data.get("error_code") or 0
        if errno and int(errno) != 0:
            msg = signin_data.get("error_msg") or signin_data.get("errmsg") or self._get_error_message(int(errno))
            msg_text = str(msg or "")
            msg_lower = msg_text.lower()
            if "已签到" in msg_text or "repeat" in msg_lower or ("signin" in msg_lower and "repeat" in msg_lower) or ("sign" in msg_lower and "repeat" in msg_lower):
                parts.append("今日已签到")
            else:
                raise RuntimeError(msg_text)
        else:
            points = _extract_points(signin_data)
            total_points += points
            parts.append(f"签到积分+{points}" if points else "签到成功")

        question_url = f"{PAN_BAIDU_COM}/act/v2/membergrowv2/getdailyquestion"
        resp = self._session.get(question_url, params={"app_id": "250528", "web": "5"}, headers=headers, timeout=20)
        resp.raise_for_status()
        question_data = _read_json(resp)
        raw["question"] = question_data
        answer = question_data.get("answer")
        ask_id = question_data.get("ask_id")
        if answer is not None and ask_id is not None:
            answer_url = f"{PAN_BAIDU_COM}/act/v2/membergrowv2/answerquestion"
            resp = self._session.get(
                answer_url,
                params={
                    "app_id": "250528",
                    "web": "5",
                    "ask_id": str(ask_id),
                    "answer": str(answer),
                },
                headers=headers,
                timeout=20,
            )
            resp.raise_for_status()
            answer_data = _read_json(resp)
            raw["answer"] = answer_data
            score = answer_data.get("score")
            gained = 0
            try:
                gained = int(score) if score is not None else 0
            except Exception:
                gained = 0
            if gained:
                total_points += gained
                parts.append(f"答题积分+{gained}")
            else:
                show_msg = answer_data.get("show_msg") or ""
                if show_msg:
                    parts.append(str(show_msg))

        message = "，".join([p for p in parts if p])
        return {"supported": True, "ok": True, "reward": total_points, "message": message, "raw": raw}
