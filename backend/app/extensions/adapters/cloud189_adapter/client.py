"""Tianyi HTTP session, login protocol and shared field decoding."""

import base64
import logging
import os
from datetime import datetime
from typing import Any, Dict, Tuple
from urllib.parse import parse_qs, urlparse

import requests

from app.extensions.adapters.base_adapter import BaseCloudDriveAdapter

logger = logging.getLogger(__package__)


class Cloud189CaptchaRequired(Exception):
    def __init__(self, captcha_token: str, image_bytes: bytes, context: Dict[str, str]):
        super().__init__("captcha required")
        self.captcha_token = captcha_token
        self.image_bytes = image_bytes
        self.context = context


class Cloud189SecondValidRequired(Exception):
    def __init__(self, message: str, context: Dict[str, Any]):
        super().__init__(message)
        self.context = context


class Cloud189Client(BaseCloudDriveAdapter):
    HOST_URL = "https://cloud.189.cn"
    AUTH_URL = "https://open.e.189.cn/api/logbox/oauth2/"

    PC_APP_ID = 8025431004
    PC_CLIENT_TYPE = 10020
    PC_RETURN_URL = "https://cloud.189.cn/main.action"

    RSA_KEY = """-----BEGIN PUBLIC KEY-----
MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDY7mpaUysvgQkbp0iIn2ezoUyh
i1zPFn0HCXloLFWT7uoNkqtrphpQ/63LEcPz1VYzmDuDIf3iGxQKzeoHTiVMSmW6
FlhDeqVOG094hFJvZeK4OzA6HVwzwnEW5vIZ7d+u61RV1bsFxmB68+8JXs3ycGcE
4anY+YzZJcyOcEGKVQIDAQAB
-----END PUBLIC KEY-----"""

    _B64MAP = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    _BI_RM = list("0123456789abcdefghijklmnopqrstuvwxyz")

    WEB_USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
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
        self._cookie_kv = {str(k): v for k, v in self.config.items()}
        self._user_name = self._cookie_kv.get("username") or self._cookie_kv.get("mobile") or ""
        self._password = self._cookie_kv.get("password") or self._cookie_kv.get("passWord") or ""
        self._ssoncookie = self._cookie_kv.get("ssoncookie") or self._cookie_kv.get("SSON") or ""
        self._protocol = (self._cookie_kv.get("protocol") or "pc").strip().lower()
        self._account_name = self._cookie_kv.get("name") or account_name or f"cloud189用户{self.index}"
        self._debug = (
            str(self._cookie_kv.get("debug", "")).strip().lower() in ("1", "true", "yes", "on")
            or os.environ.get("CLOUD_AUTO_SAVE_CLOUD189_DEBUG", "").strip() == "1"
        )

        self._session = requests.Session()
        self._session.headers.update(
            {
                "User-Agent": self.WEB_USER_AGENT,
                "Referer": "https://open.e.189.cn/",
                "Accept": "application/json;charset=UTF-8",
            }
        )
        if self._debug:
            logger.setLevel(logging.DEBUG)

        self._auth_state: Dict[str, Any] | None = None

    def _request(
        self,
        method: str,
        url: str,
        *,
        raise_status: bool = True,
        timeout: int | float = 15,
        allow_redirects: bool | None = None,
        **kwargs,
    ) -> requests.Response:
        if allow_redirects is not None:
            kwargs["allow_redirects"] = allow_redirects
        self._throttle_request()

        resp = self._session.request(method=method, url=url, timeout=timeout, **kwargs)
        if raise_status:
            resp.raise_for_status()
        return resp

    def _request_json(self, method: str, url: str, **kwargs) -> Any:
        resp = self._request(method, url, **kwargs)
        try:
            return resp.json()
        except Exception:
            raise RuntimeError((resp.text or "").strip()[:200] or "响应解析失败")

    def _request_text(self, method: str, url: str, **kwargs) -> str:
        resp = self._request(method, url, **kwargs)
        return resp.text or ""

    def _parse_time_to_ts(self, v: Any) -> int:
        if v is None:
            return 0
        if isinstance(v, (int, float)):
            return int(v)
        s = str(v).strip()
        if not s:
            return 0
        if s.isdigit():
            try:
                n = int(s)
                return n if n > 1e12 else n
            except Exception:
                pass
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y/%m/%d %H:%M:%S"):
            try:
                return int(datetime.strptime(s[:19], fmt).timestamp())
            except Exception:
                continue
        try:
            return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
        except Exception:
            return 0

    def _rsa_encrypt(self, text: str) -> str:
        try:
            import rsa
        except Exception as e:
            raise RuntimeError("缺少依赖 rsa，请先安装 requirements.txt") from e
        pub = rsa.PublicKey.load_pkcs1_openssl_pem(self.RSA_KEY.encode("utf-8"))
        enc = rsa.encrypt(text.encode("utf-8"), pub)
        b64 = base64.b64encode(enc).decode("utf-8")
        return self._b64tohex(b64)

    def _rsa_encode_dynamic(self, j_rsakey: str, text: str) -> str:
        try:
            import rsa
        except Exception as e:
            raise RuntimeError("缺少依赖 rsa，请先安装 requirements.txt") from e
        rsa_key = f"-----BEGIN PUBLIC KEY-----\n{j_rsakey}\n-----END PUBLIC KEY-----"
        pub = rsa.PublicKey.load_pkcs1_openssl_pem(rsa_key.encode("utf-8"))
        enc = rsa.encrypt(text.encode("utf-8"), pub)
        b64 = base64.b64encode(enc).decode("utf-8")
        return self._b64tohex(b64)

    def _encrypt_for_login(self, login_params: Dict[str, Any], text: str) -> str:
        key = str(login_params.get("pubKey") or login_params.get("j_rsakey") or login_params.get("j_rsaKey") or "")
        pre = str(login_params.get("pre") or "")
        if key:
            enc = self._rsa_encode_dynamic(key, text)
        else:
            enc = self._rsa_encrypt(text)
        if pre:
            return pre + enc
        return "{RSA}" + enc

    def _int2char(self, a: int) -> str:
        return self._BI_RM[a]

    def _b64tohex(self, a: str) -> str:
        d = ""
        e = 0
        for i in range(len(a)):
            if list(a)[i] != "=":
                v = self._B64MAP.index(list(a)[i])
                if 0 == e:
                    e = 1
                    d += self._int2char(v >> 2)
                    c = 3 & v
                elif 1 == e:
                    e = 2
                    d += self._int2char(c << 2 | v >> 4)
                    c = 15 & v
                elif 2 == e:
                    e = 3
                    d += self._int2char(c)
                    d += self._int2char(v >> 2)
                    c = 3 & v
                else:
                    e = 0
                    d += self._int2char(c << 2 | v >> 4)
                    d += self._int2char(15 & v)
        if e == 1:
            d += self._int2char(c << 2)
        return d

    def _get_login_url_params(self) -> Dict[str, Any]:
        url = f"{self.HOST_URL}/api/portal/loginUrl.action"
        params = {"pageId": 1, "redirectURL": f"{self.HOST_URL}/main.action"}
        resp = self._request("GET", url, params=params, timeout=15, allow_redirects=True)

        parsed = urlparse(resp.url)
        qs = parse_qs(parsed.query or "")
        lt = (qs.get("lt") or [""])[0] or ""
        req_id = (qs.get("reqId") or [""])[0] or ""
        app_id = (qs.get("appId") or [""])[0] or ""
        if resp.url.rstrip("/") in (f"{self.HOST_URL}/web/main", f"{self.HOST_URL}/web/main/"):
            raise RuntimeError("当前会话疑似已登录但状态异常，请清空 Cookie 后重试登录")
        if not lt or not req_id or not app_id:
            raise RuntimeError("页面已过期，刷新页面后重试")

        headers = {
            "lt": lt,
            "reqId": req_id,
            "reqid": req_id,
            "origin": "https://open.e.189.cn",
            "referer": resp.url,
        }

        conf_url = f"{self.HOST_URL.replace('cloud.189.cn', 'open.e.189.cn')}/api/logbox/oauth2/appConf.do"
        conf = self._request_json(
            "POST",
            conf_url,
            headers=headers,
            data={"version": "2.0", "appKey": app_id},
            timeout=15,
        )
        if not isinstance(conf, dict) or str(conf.get("result")) != "0":
            raise RuntimeError(conf.get("msg") or "页面已过期，刷新页面后重试")
        data = conf.get("data") or {}
        if not isinstance(data, dict) or not data:
            raise RuntimeError("页面已过期，刷新页面后重试")

        encrypt_url = f"{self.HOST_URL.replace('cloud.189.cn', 'open.e.189.cn')}/api/logbox/config/encryptConf.do"
        enc = self._request_json("POST", encrypt_url, headers=headers, data={"appId": app_id}, timeout=15)
        if not isinstance(enc, dict) or int(enc.get("result", 1)) != 0:
            raise RuntimeError("页面已过期，刷新页面后重试")
        enc_data = enc.get("data") or {}
        if not isinstance(enc_data, dict) or not enc_data:
            raise RuntimeError("页面已过期，刷新页面后重试")

        out: Dict[str, Any] = dict(data)
        out.update(
            {
                "lt": lt,
                "reqId": req_id,
                "appKey": app_id,
                "pre": str(enc_data.get("pre") or ""),
                "pubKey": str(enc_data.get("pubKey") or ""),
                "dynamicCheck": "FALSE",
                "cb_SaveName": str(data.get("cb_SaveName") or "3"),
                "state": str(data.get("state") or ""),
            }
        )
        return out

    def _need_captcha(self, login_params: Dict[str, Any], username: str) -> bool:
        url = f"{self.AUTH_URL}needcaptcha.do"
        enc_user = self._encrypt_for_login(login_params, username)
        post_data = {
            "accountType": str(login_params.get("accountType") or "01"),
            "userName": enc_user,
            "appKey": str(login_params.get("appKey") or "cloud"),
        }
        lt = str(login_params.get("lt") or "")
        req_id = str(login_params.get("reqId") or "")
        resp = self._session.post(
            url,
            data=post_data,
            headers={"lt": lt, "REQID": req_id, "reqId": req_id},
            timeout=15,
        )
        resp.raise_for_status()
        try:
            v = resp.json()
        except Exception:
            v = (resp.text or "").strip()
        try:
            return int(v) == 1
        except Exception:
            return str(v).strip() == "1"

    def _get_captcha_image(self, login_params: Dict[str, Any]) -> Tuple[str, str, bytes]:
        lt = str(login_params.get("lt") or "")
        req_id = str(login_params.get("reqId") or "")
        captcha_token = str(login_params.get("captchaToken") or "")
        if captcha_token:
            img_url = f"{self.AUTH_URL}picCaptcha.do"
            img = self._request("GET", img_url, params={"token": captcha_token}, timeout=30)
            return captcha_token, "", img.content or b""

        app_id = str(login_params.get("appKey") or login_params.get("appId") or "cloud")
        uuid_url = f"{self.AUTH_URL}getUUID.do"
        j = self._request_json(
            "POST",
            uuid_url,
            data={"appId": app_id},
            headers={"lt": lt, "reqId": req_id},
            timeout=30,
        )
        if not isinstance(j, dict) or int(j.get("result", 1)) != 0:
            raise RuntimeError("获取验证码失败，请刷新重试")
        token = str(j.get("encryuuid") or "")
        encode_uuid = str(j.get("encodeuuid") or "")
        if not token or not encode_uuid:
            raise RuntimeError("获取验证码失败，请刷新重试")

        img_url = f"{self.AUTH_URL}image.do"
        img = self._request(
            "GET",
            img_url,
            params={"uuid": encode_uuid, "REQID": req_id},
            headers={"lt": lt, "reqId": req_id},
            timeout=30,
        )
        return token, encode_uuid, img.content or b""

    def _login_submit(
        self,
        username: str,
        password: str,
        captcha_code: str,
        login_params: Dict[str, Any],
    ) -> Dict[str, Any]:
        url = f"{self.AUTH_URL}loginSubmit.do"
        lt = str(login_params.get("lt") or "")
        req_id = str(login_params.get("reqId") or "")
        if lt:
            self._session.headers.update({"lt": lt, "reqId": req_id})

        return_url = str(login_params.get("returnUrl") or "")
        param_id = str(login_params.get("paramId") or "")
        if not return_url or not param_id:
            raise RuntimeError("页面已过期，刷新页面后重试")

        enc_user = self._encrypt_for_login(login_params, username)
        enc_pwd = self._encrypt_for_login(login_params, password)

        captcha_type = str(login_params.get("captchaType") or ("1" if captcha_code else "0"))
        data = {
            "version": "v2.0",
            "appKey": str(login_params.get("appKey") or "cloud"),
            "accountType": str(login_params.get("accountType") or "01"),
            "userName": enc_user,
            "epd": enc_pwd,
            "captchaType": captcha_type,
            "validateCode": captcha_code or str(login_params.get("validateCode") or ""),
            "smsValidateCode": captcha_code or str(login_params.get("smsValidateCode") or ""),
            "captchaToken": str(login_params.get("captchaToken") or ""),
            "returnUrl": return_url,
            "mailSuffix": str(login_params.get("mailSuffix") or "@189.cn"),
            "dynamicCheck": str(login_params.get("dynamicCheck") or "FALSE"),
            "clientType": str(login_params.get("clientType") or "1"),
            "cb_SaveName": str(login_params.get("cb_SaveName") or "3"),
            "isOauth2": str(login_params.get("isOauth2") or "true").lower(),
            "state": str(login_params.get("state") or ""),
            "paramId": param_id,
        }
        headers = {"lt": lt, "reqId": req_id, "REQID": req_id}
        if self._protocol != "web":
            headers.update(
                {
                    "Referer": "https://open.e.189.cn/api/logbox/oauth2/unifyAccountLogin.do",
                    "Cookie": f"LT={lt}",
                    "X-Requested-With": "XMLHttpRequest",
                }
            )
        return self._request_json("POST", url, data=data, headers=headers, timeout=15)

    def _login_by_username_password(self, username: str, password: str, captcha_code: str = "") -> bool:
        try:
            self._session.cookies.clear()
        except Exception:
            pass
        try:
            self._session.headers.pop("Cookie", None)
        except Exception:
            pass
        login_params = self._get_login_url_params()
        need = self._need_captcha(login_params, username)
        if need and not captcha_code:
            captcha_token, _, img = self._get_captcha_image(login_params)
            ctx = dict(login_params)
            ctx["captchaToken"] = captcha_token
            ctx["captchaType"] = "1"
            raise Cloud189CaptchaRequired(captcha_token, img, ctx)
        j = self._login_submit(username, password, captcha_code, login_params)
        if isinstance(j, dict) and int(j.get("result", 1)) == 0:
            to_url = j.get("toUrl") or ""
            if to_url:
                self._session.get(to_url, timeout=15)
            return True
        if isinstance(j, dict) and int(j.get("result", 1)) in (-133, -134):
            result = int(j.get("result", 1))
            msg = j.get("msg") or "需要二次设备校验"
            ctx = dict(login_params)
            ctx["second_mode"] = "sms" if result == -133 else "psw"
            for k in ("mobile", "showName", "apToken", "isSystem", "romaSecondAuth"):
                if k in j:
                    ctx[k] = j.get(k)
            raise Cloud189SecondValidRequired(msg, ctx)
        msg = (j or {}).get("msg") if isinstance(j, dict) else ""
        raise RuntimeError(msg or "登录失败")

    def _second_valid_send_sms(self, login_params: Dict[str, Any], mobile: str) -> Dict[str, Any]:
        url = f"{self.AUTH_URL}sendSmsCodeForSecondAuth.do"
        lt = str(login_params.get("lt") or "")
        req_id = str(login_params.get("reqId") or "")
        app_key = str(login_params.get("appKey") or self.PC_APP_ID)
        if not (lt and req_id and mobile):
            raise RuntimeError("二次校验会话已失效，请重新登录")
        resp = self._session.post(
            url,
            data={"mobile": mobile, "appKey": app_key},
            headers={"lt": lt, "reqId": req_id},
            timeout=20,
        )
        resp.raise_for_status()
        return resp.json()

    def _second_valid_submit_sms(self, login_params: Dict[str, Any], mobile: str, username: str, sms_code: str) -> Dict[str, Any]:
        url = f"{self.AUTH_URL}submitForSecondAuth.do"
        lt = str(login_params.get("lt") or "")
        req_id = str(login_params.get("reqId") or "")
        key = str(login_params.get("pubKey") or login_params.get("j_rsakey") or login_params.get("j_rsaKey") or "")
        if not (lt and req_id and key and mobile and sms_code):
            raise RuntimeError("二次校验会话已失效，请重新登录")

        enc_user = self._encrypt_for_login(login_params, username)
        enc_code = self._encrypt_for_login(login_params, sms_code)

        return_url = str(login_params.get("returnUrl") or "")
        param_id = str(login_params.get("paramId") or "")
        if not return_url or not param_id:
            raise RuntimeError("二次校验会话已失效，请重新登录")

        data = {
            "mobile": mobile,
            "appKey": str(login_params.get("appKey") or self.PC_APP_ID),
            "userName": enc_user,
            "epd": enc_code,
            "accountType": str(login_params.get("accountType") or "02"),
            "returnUrl": return_url,
            "isOauth2": str(login_params.get("isOauth2") or "false").lower(),
            "cb_SaveName": str(login_params.get("cb_SaveName") or "3"),
            "state": str(login_params.get("state") or ""),
            "paramId": param_id,
        }
        resp = self._session.post(
            url,
            data=data,
            headers={
                "lt": lt,
                "reqId": req_id,
                "Referer": "https://open.e.189.cn/api/logbox/oauth2/unifyAccountLogin.do",
                "Cookie": f"LT={lt}",
                "X-Requested-With": "XMLHttpRequest",
            },
            timeout=20,
        )
        resp.raise_for_status()
        return resp.json()
