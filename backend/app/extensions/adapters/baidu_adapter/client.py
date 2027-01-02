"""Baidu PCS and Pan endpoints, request handling and API payloads."""

import re
import json
import time
import random
import logging
import hashlib
from contextlib import contextmanager
from contextvars import ContextVar
from html.parser import HTMLParser
from typing import Dict, List, Optional, Any
from urllib.parse import urlparse

import requests

from app.extensions.adapters.base_adapter import BaseCloudDriveAdapter

logger = logging.getLogger(__package__)

PCS_BAIDU_COM = "https://pcs.baidu.com"
PAN_BAIDU_COM = "https://pan.baidu.com"

_listing_budget = ContextVar('baidu_listing_budget', default=None)


@contextmanager
def bounded_listing():
    # Nested directory lookups and pagination share one budget per operation.
    if _listing_budget.get() is not None:
        yield
        return
    token = _listing_budget.set((time.monotonic() + 35, 128))
    try:
        yield
    finally:
        _listing_budget.reset(token)

PCS_UA = "softxm;netdisk"
PAN_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_14_6) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/77.0.3865.75 Safari/537.36"

PCS_HEADERS = {"User-Agent": PCS_UA}
PAN_HEADERS = {"User-Agent": PAN_UA}

PCS_APP_ID = "778750"
PAN_APP_ID = "250528"


def _calu_md5(data: str) -> str:
    """计算 MD5"""
    return hashlib.md5(data.encode("utf-8")).hexdigest()


def _now_timestamp() -> int:
    """当前时间戳（秒）"""
    return int(time.time())


def _dump_json(obj: Any) -> str:
    """JSON 序列化"""
    return json.dumps(obj, separators=(",", ":"))


class PcsNode:
    """PCS API 节点"""
    QUOTA = "rest/2.0/pcs/quota"
    FILE = "rest/2.0/pcs/file"

    @classmethod
    def url(cls, node: str) -> str:
        return f"{PCS_BAIDU_COM}/{node}"


class PanNode:
    """PAN API 节点"""
    TRANSFER_SHARED = "share/transfer"
    SHARE = "share/set"
    SHARED_PATH_LIST = "share/list"
    SHARED_RECORD = "share/record"
    SHARED_CANCEL = "share/cancel"
    SHARED_PASSWORD = "share/surlinfoinrecord"
    GETCAPTCHA = "api/getcaptcha"
    CLOUD = "rest/2.0/services/cloud_dl"
    USER_PRODUCTS = "rest/2.0/membership/user"
    FILE = "api/list"

    @classmethod
    def url(cls, node: str) -> str:
        return f"{PAN_BAIDU_COM}/{node}"


class _SharePageParser(HTMLParser):
    """Read inline JSON data blocks, never executable or external scripts."""

    def __init__(self):
        super().__init__()
        self.share = None
        self._populated = False
        self._parts = None

    def handle_starttag(self, tag, attrs):
        if tag != "script" or self._populated:
            return
        attrs = dict(attrs)
        mime = (attrs.get("type") or "").split(";", 1)[0].strip().lower()
        if "src" not in attrs and mime in ("application/json", "text/json"):
            self._parts = []

    def handle_data(self, data):
        if self._parts is not None:
            self._parts.append(data)

    def handle_endtag(self, tag):
        if tag != "script" or self._parts is None:
            return
        payload = "".join(self._parts)
        self._parts = None
        try:
            data = json.loads(payload)
        except (ValueError, RecursionError):
            return
        if not isinstance(data, dict) or not str(data.get("shareid", "")).isdigit():
            return
        if not str(data.get("share_uk") or data.get("uk") or "").isdigit():
            return
        files = data.get("file_list")
        if isinstance(files, dict):
            files = files.get("list")
        if isinstance(files, list) and all(
            isinstance(item, dict) and "fs_id" in item and "server_filename" in item
            for item in files
        ):
            self.share = data
            self._populated = bool(files)


class BaiduClient(BaseCloudDriveAdapter):
    ERROR_CODES = {
        -6: "认证失败，请检查Cookie是否有效",
        -9: "文件不存在或已被删除",
        -62: "需要输入验证码",
        -65: "百度请求被限流，请稍后重试",
        429: "百度请求被限流，请稍后重试",
        -1: "分享链接不存在",
        -3: "转存文件数超过限制",
        -7: "分享文件夹等待审核中",
        -21: "您的账户被锁定",
        1: "百度分享响应解析失败，请稍后重试",
        2: "参数错误",
        4: "分享提取码错误",
        12: "转存文件失败",
        105: "分享链接已过期",
        111: "有其他异步任务正在执行",
        145: "分享链接已失效",
        200025: "提取码错误",
        31061: "文件已存在",
        31066: "目录不存在",
        31299: "文件夹创建失败",
    }

    def __init__(
        self,
        cookie: str = "",
        index: int = 0,
        config: dict | None = None,
        account_name: str = "",
        no_login: bool = False,
    ):
        super().__init__(cookie, index, config=config, no_login=no_login)
        self._cookies_dict: Dict[str, str] = {}
        self._session: Optional[requests.Session] = None
        self._bduss: str = ""
        self._user_id: Optional[int] = None

        # 解析 cookie 并创建 session
        if cookie:
            self._parse_cookies(cookie)
            self._init_session()

    def _parse_cookies(self, cookie: str):
        """解析 cookie 字符串"""
        for item in cookie.split(";"):
            item = item.strip()
            if "=" in item:
                k, v = item.split("=", 1)
                self._cookies_dict[k.strip()] = v.strip()

        self._bduss = self._cookies_dict.get("BDUSS", "")

    def _init_session(self):
        """初始化 requests session"""
        self._session = requests.Session()
        self._session.cookies.update(self._cookies_dict)

    def _get_error_message(self, errno: int) -> str:
        """获取错误码对应的提示信息"""
        return self.ERROR_CODES.get(errno, f"未知错误 (errno={errno})")

    def _get_headers(self, url: str) -> Dict[str, str]:
        """根据 URL 选择合适的请求头"""
        if PCS_BAIDU_COM in url:
            return dict(PCS_HEADERS)
        return dict(PAN_HEADERS)

    def _get_app_id(self, url: str) -> str:
        """根据 URL 选择合适的 app_id"""
        if PCS_BAIDU_COM in url:
            return PCS_APP_ID
        return PAN_APP_ID

    def _request(
        self,
        method: str,
        url: str,
        params: Optional[Dict[str, str]] = None,
        headers: Optional[Dict[str, str]] = None,
        data: Any = None,
        **kwargs,
    ) -> requests.Response:
        """发送 HTTP 请求"""
        if not self._session:
            raise Exception("Session 未初始化，请检查 Cookie")
        self._throttle_request()
        timeout = 30
        budget = _listing_budget.get()
        if budget is not None:
            deadline, remaining = budget
            timeout = min(timeout, deadline - time.monotonic())
            if remaining <= 0 or timeout <= 0:
                raise TimeoutError("百度目录读取超时或请求过多，请缩小分享范围")
            _listing_budget.set((deadline, remaining - 1))
        if params is None:
            params = {}
        if params:
            params["app_id"] = self._get_app_id(url)

        if headers is None:
            headers = self._get_headers(url)

        try:
            resp = self._session.request(
                method,
                url,
                params=params,
                headers=headers,
                data=data,
                timeout=timeout,
                **kwargs,
            )
            if budget is not None and time.monotonic() >= deadline:
                raise TimeoutError("百度目录读取超时，请缩小分享范围")
            return resp
        except Exception as e:
            logger.error(f"[Baidu] HTTP 请求失败: {e}")
            raise

    def _check_response(self, info: Dict) -> Dict:
        """检查响应结果，处理错误码"""
        errno = info.get("errno") or info.get("error_code") or 0
        if errno != 0:
            error_msg = info.get("errmsg") or info.get("error_msg") or self._get_error_message(errno)
            logger.error(f"[Baidu] API 错误: errno={errno}, msg={error_msg}")
        return info

    def _list_pages(self, fetch, size: int, key: str) -> Dict:
        """Reject partial or inconsistent listings before exposing any results."""
        rows, seen = [], set()
        more, total = False, None
        for page in range(1, 101):
            info = fetch(page)
            if not isinstance(info, dict):
                raise ValueError("百度目录分页响应异常")
            errno = int(info.get("errno") or info.get("error_code") or 0)
            if errno:
                raise ValueError(self._get_error_message(errno))
            entries = info.get("list")
            if not isinstance(entries, list) or (more and not entries):
                raise ValueError("百度目录分页缺失")
            for item in entries:
                identity = str(item.get(key) or "") if isinstance(item, dict) else ""
                if not identity or identity in seen:
                    raise ValueError("百度目录分页重复或缺少文件标识")
                seen.add(identity)
                rows.append(item)

            flag = str(info.get("has_more", "")).lower()
            if str(info.get("total")).isdigit():
                count = int(info["total"])
                if total is not None and total != count:
                    raise ValueError("百度目录分页期间文件数发生变化")
                total = count
            more = flag in ("1", "true") or (total is not None and len(rows) < total)
            if not entries and more:
                raise ValueError("百度目录分页返回空页")
            if flag in ("0", "false") or (not more and (total is not None or len(entries) < size)):
                if total is not None and len(rows) != total:
                    raise ValueError("百度目录分页与声明的文件数不符")
                return dict(info, list=rows)
        raise ValueError("百度目录分页过多，请选择更小的子目录")

    @bounded_listing()
    def _api_list(self, remotepath: str, *, missing_ok: bool = False) -> Dict:
        """调用文件列表 API"""

        url = PanNode.url(PanNode.FILE)
        params = {
            "clienttype": "0",
            "app_id": "250528",
            "web": "1",
            "channel": "chunlei",
            "dp-logid": '81153300882182800128',
            "order": "time",
            "desc": "1",
            "num": "200",
            "dir": remotepath,
        }

        def fetch(page):
            resp = self._request("POST", url, params=dict(params, page=str(page)))
            if resp.status_code == 429:
                raise ValueError(self._get_error_message(429))
            if not resp.ok:
                raise ValueError(f"百度目录读取失败（HTTP {resp.status_code}）")
            info = resp.json()
            # Only an absent parent on the first page confirms a missing path.
            if missing_ok and page == 1 and int(info.get("errno") or info.get("error_code") or 0) in (-9, 31066):
                return {"list": []}
            return self._check_response(info)

        return self._list_pages(fetch, int(params["num"]), "path")

    def _api_makedir(self, directory: str) -> Dict:
        """调用创建目录 API"""
        url = PcsNode.url(PcsNode.FILE)
        params = {
            "method": "mkdir",
            "path": directory,
        }
        resp = self._request("GET", url, params=params)
        return self._check_response(resp.json())

    def _api_file_operate(self, operate: str, param: List[Dict[str, str]]) -> Dict:
        """调用文件操作 API（移动、重命名、删除等）"""
        url = PcsNode.url(PcsNode.FILE)
        params = {"method": operate}
        data = {"param": _dump_json({"list": param})}
        resp = self._request("POST", url, params=params, data=data)
        return self._check_response(resp.json())

    def _shared_init_url(self, shared_url: str) -> str:
        """获取分享初始化 URL"""
        u = urlparse(shared_url)
        surl = u.path.split("/s/1")[-1]
        return f"https://pan.baidu.com/share/init?surl={surl}"

    def _api_access_shared(
        self,
        shared_url: str,
        password: str,
        vcode_str: str = "",
        vcode: str = "",
    ) -> Dict:
        """访问分享链接（验证提取码）"""
        url = "https://pan.baidu.com/share/verify"
        init_url = self._shared_init_url(shared_url)

        params = {
            "surl": init_url.split("surl=")[-1],
            "t": str(_now_timestamp() * 1000),
            "channel": "chunlei",
            "web": "1",
            "bdstoken": "null",
            "clienttype": "0",
        }
        data = {
            "pwd": password,
            "vcode": vcode,
            "vcode_str": vcode_str,
        }

        headers = dict(PAN_HEADERS)
        headers["Referer"] = init_url

        resp = self._request("POST", url, params=params, headers=headers, data=data)
        if resp.status_code == 429:
            return {"errno": 429}

        # 更新 cookies
        self._session.cookies.update(resp.cookies.get_dict())

        return self._check_response(resp.json())

    def _api_shared_paths(self, shared_url: str) -> Dict:
        """获取分享文件列表（从 HTML 解析）"""
        resp = self._request("GET", shared_url, params=None)
        if resp.status_code == 429:
            return {"errno": 429}
        html = resp.text

        # 更新 cookies
        self._session.cookies.update(resp.cookies.get_dict())

        # 解析 yunData.setData 或 locals.mset
        match = re.search(r"(?:yunData\.setData|locals\.mset)\((.+?)\);", html)
        legacy = None
        if match:
            try:
                legacy = json.loads(match.group(1))
            except json.JSONDecodeError:
                pass
            if isinstance(legacy, dict):
                files = legacy.get("file_list")
                if isinstance(files, dict):
                    files = files.get("list")
                error = str(legacy.get("errno") or legacy.get("error_code") or 0) != "0"
                if (isinstance(files, list) and files) or error:
                    return legacy

        parser = _SharePageParser()
        try:
            parser.feed(html)
            parser.close()
        except (ValueError, AssertionError):
            pass
        if parser.share is not None:
            return parser.share
        if isinstance(legacy, dict):
            return legacy
        logger.error("[Baidu] 无法解析分享页面数据")
        return {}

    def _api_list_shared_paths(
        self,
        sharedpath: str,
        uk: int,
        share_id: int,
        page: int = 1,
        size: int = 100,
    ) -> Dict:
        """获取分享目录下的文件列表"""
        url = PanNode.url(PanNode.SHARED_PATH_LIST)
        params = {
            "channel": "chunlei",
            "clienttype": "0",
            "web": "1",
            "page": str(page),
            "num": str(size),
            "dir": sharedpath,
            "t": str(random.random()),
            "uk": str(uk),
            "shareid": str(share_id),
            "desc": "1",
            "order": "other",
            "bdstoken": "null",
            "showempty": "0",
        }
        resp = self._request("GET", url, params=params)
        if resp.status_code == 429:
            return {"errno": 429}
        return self._check_response(resp.json())

    def _api_transfer_shared_paths(
        self,
        remotedir: str,
        fs_ids: List[int],
        uk: int,
        share_id: int,
        bdstoken: str,
        shared_url: str,
    ) -> Dict:
        """转存分享文件"""
        url = PanNode.url(PanNode.TRANSFER_SHARED)
        params = {
            "shareid": str(share_id),
            "from": str(uk),
            "bdstoken": bdstoken,
            "channel": "chunlei",
            "clienttype": "0",
            "web": "1",
        }
        data = {
            "fsidlist": _dump_json(fs_ids),
            "path": remotedir,
        }

        headers = dict(PAN_HEADERS)
        headers["X-Requested-With"] = "XMLHttpRequest"
        headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
        headers["Origin"] = "https://pan.baidu.com"
        headers["Referer"] = shared_url

        resp = self._request("POST", url, params=params, headers=headers, data=data)
        info = resp.json()

        # 处理嵌套错误码
        if info.get("info") and info["info"][0].get("errno"):
            info["errno"] = info["info"][0]["errno"]

        return self._check_response(info)
