from __future__ import annotations

import base64
import json
import logging
import os
import re
import threading
import time
import urllib.parse
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Any

import requests
from cachetools import TTLCache
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.errors import bad_request
from app.db.session import engine
from app.extensions.runtime.adapter_registry import AdapterRegistry
from app.models.drive_account import DriveAccount
from app.models.resource_search_source import ResourceSearchSource
from app.services.invalid_share_links import list_invalid_shareurls


SOURCE_KEYS = ("cloudsaver", "pansou")
PANSOU_RECHECK_DEFAULT = 8


# 中文数字与“第”在标题里相当于分隔符，不视为“被包在别的词里”
_CN_NUMERAL_CHARS = set("零一二三四五六七八九十百千万亿两")


def _is_cjk(char: str) -> bool:
    return bool(char) and "\u4e00" <= char <= "\u9fff"


def _is_glue_char(char: str, *, right_side: bool) -> bool:
    """该字符是否会把关键词“粘”在别的词里（普通中文才算，中文数字与右侧的“第”不算）。"""
    if not _is_cjk(char):
        return False
    if char in _CN_NUMERAL_CHARS:
        return False
    if right_side and char == "第":
        return False
    return True


def _token_boundary_ok(text: str, token: str) -> bool:
    """关键词是否至少有一次“独立出现”（两侧都不是粘连中文）。"""
    start = 0
    found = False
    while True:
        index = text.find(token, start)
        if index < 0:
            break
        found = True
        left = text[index - 1] if index > 0 else ""
        right = text[index + len(token)] if index + len(token) < len(text) else ""
        if not _is_glue_char(left, right_side=False) and not _is_glue_char(right, right_side=True):
            return True
        start = index + 1
    # 没出现过的词交给包含性判断处理，这里不拦
    return not found


def _keyword_boundary_ok(title: str, keyword: str) -> bool:
    """标题里的搜索词是否独立出现；左右任意一边是普通中文即视为被包在别的词里。"""
    text = str(title or "").lower()
    tokens = [part for part in re.split(r"\s+", str(keyword or "").strip().lower()) if part]
    if not tokens:
        return True
    return all(_token_boundary_ok(text, token) for token in tokens)


def _title_contains_keyword(title: str, keyword: str) -> bool:
    """标题是否命中搜索词：忽略大小写与空白，多个词要求全部命中。

    上游搜索（pansou 等）会返回模糊相关结果，需要用它把“不带搜索词”的条目挡掉。
    """
    kw = str(keyword or "").strip()
    if not kw:
        return True
    text = re.sub(r"\s+", "", str(title or "")).lower()
    tokens = [re.sub(r"\s+", "", part).lower() for part in kw.split() if part.strip()]
    if not tokens:
        return True
    return all(token in text for token in tokens)
EXTERNAL_TIMEOUT = (15, 200)
logger = logging.getLogger(__name__)

# Only the source batches are shared. Filtering and validation mutate per-request copies.
_search_cache_ttl = 300
_search_cache = TTLCache(maxsize=500, ttl=_search_cache_ttl)
_search_cache_lock = threading.Condition()
_search_flights = {}


class _SearchFlight:
    def __init__(self, cancelled):
        self.clients = [cancelled]
        self.batches = []
        self.done = False

    def is_set(self):
        with _search_cache_lock:
            return all(event is not None and event.is_set() for event in self.clients)

    def wait(self, seconds):
        # A disconnected UI must not cancel the recheck for a waiting task.
        end = time.monotonic() + seconds
        while (remaining := end - time.monotonic()) > 0:
            with _search_cache_lock:
                for event in self.clients:
                    if event is None or not event.is_set():
                        break
                else:
                    return True
            if event is None:
                time.sleep(remaining)
                break
            event.wait(remaining)
        return self.is_set()

    def follow(self, cancelled, deliver):
        index = 0
        while not (cancelled and cancelled.is_set()):
            with _search_cache_lock:
                if index == len(self.batches):
                    if self.done:
                        return
                    _search_cache_lock.wait(timeout=0.5 if cancelled else None)
                    continue
                items = self.batches[index]
                index += 1
            deliver(items)


def _get_search_cache_ttl() -> int:
    try:
        from app.models.system_setting import SystemSetting
        from app.db.session import SessionLocal
        with SessionLocal() as db:
            row = db.query(SystemSetting).filter(SystemSetting.key == "preview_cache_ttl_seconds").first()
            if row and row.value:
                return max(30, min(3600, int(row.value)))
    except Exception:
        pass
    return 300


def _update_search_cache_ttl() -> None:
    global _search_cache, _search_cache_ttl
    ttl = _get_search_cache_ttl()
    with _search_cache_lock:
        if ttl != _search_cache_ttl:
            _search_cache_ttl = ttl
            _search_cache = TTLCache(maxsize=500, ttl=ttl)
            _search_flights.clear()


def cache_clear() -> None:
    with _search_cache_lock:
        _search_cache.clear()
        _search_flights.clear()

SUPPORTED_CLOUD_TYPES = {
    "quark",
    "pan123",
    "pan115",
    "cloud115",
    "uc",
    "tianyi",
    "cloud189",
    "aliyun",
    "xunlei",
    "baidupan",
    "baidu",
}


def _normalize_drive_type(value: str | None) -> str | None:
    v = str(value or "").strip()
    if not v:
        return None
    k = v.lower()
    mapping = {
        "pan115": "115",
        "cloud115": "115",
        "115": "115",
        "pan123": "123pan",
        "123pan": "123pan",
        "tianyi": "cloud189",
        "cloud189": "cloud189",
        "baidupan": "baidu",
        "baidu": "baidu",
        "quark": "quark",
        "uc": "uc",
        "aliyun": "aliyun",
        "xunlei": "xunlei",
    }
    return mapping.get(k) or k


def _pansou_cloud_type(value: str | None) -> str | None:
    dt = _normalize_drive_type(value)
    if not dt:
        return None
    mapping = {
        "115": "115",
        "123pan": "123",
        "cloud189": "tianyi",
        "baidu": "baidu",
        "quark": "quark",
        "uc": "uc",
        "aliyun": "aliyun",
        "xunlei": "xunlei",
        "cloud139" : "mobile",
        "guangya": "guangya"
    }
    return mapping.get(dt)


def _debug_enabled() -> bool:
    return os.getenv("DEBUG", "0").strip().lower() in {"1", "true", "yes", "y", "on"}


def _mask_secret(value: str, keep: int = 2) -> str:
    v = str(value or "").strip()
    if not v:
        return ""
    if len(v) <= keep:
        return "*" * len(v)
    return v[:keep] + "*" * (len(v) - keep)


def _redact(obj: Any) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            key = str(k).lower()
            if key in {"password", "passwd"}:
                out[k] = "***"
            elif key in {"token", "access_token", "refresh_token", "authorization"}:
                out[k] = _mask_secret(str(v), keep=4)
            elif key in {"cookie", "cookies"}:
                out[k] = "***"
            else:
                out[k] = _redact(v)
        return out
    if isinstance(obj, list):
        return [_redact(x) for x in obj]
    return obj


def _truncate_text(text: str, max_chars: int = 20000) -> str:
    if max_chars <= 0:
        return text
    if len(text) <= max_chars:
        return text
    head = text[: max_chars // 2]
    tail = text[-max_chars // 2 :]
    return f"{head}\n... (truncated, total_chars={len(text)}) ...\n{tail}"


def _log_debug(label: str, payload: Any) -> None:
    if not (_debug_enabled() or logger.isEnabledFor(logging.DEBUG)):
        return
    try:
        text = json.dumps(_redact(payload), ensure_ascii=False, indent=2, default=str)
    except Exception:
        text = repr(_redact(payload))
    msg = f"{label}={_truncate_text(text)}"
    if _debug_enabled():
        pass


def _loads(value: str) -> dict[str, Any]:
    try:
        obj = json.loads(value or "")
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _dumps(value: dict[str, Any]) -> str:
    return json.dumps(value or {}, ensure_ascii=False)


def ensure_default_sources(db: Session) -> dict[str, ResourceSearchSource]:
    try:
        existing = {r.key: r for r in db.execute(select(ResourceSearchSource)).scalars().all()}
    except OperationalError as e:
        if "no such table: resource_search_sources" not in str(e):
            raise
        ResourceSearchSource.__table__.create(bind=engine, checkfirst=True)
        existing = {r.key: r for r in db.execute(select(ResourceSearchSource)).scalars().all()}
    changed = False
    for key in SOURCE_KEYS:
        if key in existing:
            continue
        enabled = False
        row = ResourceSearchSource(key=key, enabled=enabled, config_json=_dumps({}))
        db.add(row)
        db.flush()
        existing[key] = row
        changed = True
    if changed:
        db.flush()
    return existing


def _pansou_recheck_delay(cfg: dict[str, Any]) -> int:
    seconds = cfg.get("recheck_delay_seconds")
    return seconds if type(seconds) is int and 0 <= seconds <= 30 else PANSOU_RECHECK_DEFAULT


def list_sources(db: Session) -> list[dict[str, Any]]:
    rows = ensure_default_sources(db)
    out: list[dict[str, Any]] = []
    for key in SOURCE_KEYS:
        row = rows[key]
        cfg = _loads(row.config_json or "")
        item: dict[str, Any] = {"key": row.key, "enabled": bool(row.enabled), "server": None, "username": None, "password": None, "token": None}
        if key == "cloudsaver":
            item["server"] = cfg.get("server") or None
            item["username"] = cfg.get("username") or None
            item["token"] = cfg.get("token") or None
            item["password"] = None
        elif key == "pansou":
            item["server"] = cfg.get("server") or None
            item["recheck_delay_seconds"] = _pansou_recheck_delay(cfg)
        out.append(item)
    return out


def update_source(db: Session, key: str, payload: dict[str, Any]) -> ResourceSearchSource:
    key = str(key or "").strip()
    if key not in SOURCE_KEYS:
        raise bad_request("RESOURCE_SEARCH_SOURCE_INVALID", "不支持的搜索源")

    rows = ensure_default_sources(db)
    row = rows[key]
    cfg = _loads(row.config_json or "")

    if "enabled" in payload and payload["enabled"] is not None:
        row.enabled = bool(payload["enabled"])

    if "server" in payload and payload["server"] is not None:
        cfg["server"] = str(payload["server"] or "").strip()

    if key == "pansou":
        if payload.get("recheck_delay_seconds") is not None:
            cfg["recheck_delay_seconds"] = payload["recheck_delay_seconds"]
        row.config_json = _dumps(cfg)
        db.flush()
        return row

    if "username" in payload and payload["username"] is not None:
        cfg["username"] = str(payload["username"] or "").strip()
    if "token" in payload and payload["token"] is not None:
        cfg["token"] = str(payload["token"] or "").strip()

    if "password" in payload and payload["password"] is not None:
        pw = str(payload["password"] or "")
        if pw.strip():
            cfg["password"] = pw

    row.config_json = _dumps(cfg)
    db.flush()
    return row


def _iso_to_cst(iso_time_str: str) -> str:
    from datetime import datetime, timezone, timedelta

    try:
        dt = datetime.fromisoformat(str(iso_time_str))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_cst = dt.astimezone(timezone(timedelta(hours=8)))
        return dt_cst.strftime("%Y-%m-%d") if dt_cst.year >= 1970 else ""
    except Exception:
        return ""


class CloudSaverClient:
    def __init__(self, server: str):
        self.server = server.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})

    def set_auth(self, username: str, password: str, token: str = "") -> None:
        self.username = username
        self.password = password
        self.token = token
        if token:
            self.session.headers.update({"Authorization": f"Bearer {token}"})
        else:
            self.session.headers.pop("Authorization", None)

    def login(self) -> dict[str, Any]:
        url = f"{self.server}/api/user/login"
        _log_debug("[cloudsaver.login] request", {"url": url, "username": self.username})
        res = self.session.post(url, json={"username": self.username, "password": self.password}, timeout=EXTERNAL_TIMEOUT)
        data = res.json()
        _log_debug("[cloudsaver.login] response", {"status_code": res.status_code, "json": data})
        if data.get("success"):
            token = ((data.get("data") or {}).get("token")) or ""
            self.token = token
            self.session.headers.update({"Authorization": f"Bearer {token}"})
            return {"success": True, "token": token}
        return {"success": False, "message": data.get("message") or "CloudSaver 登录失败"}

    def search(self, keyword: str, last_message_id: str = "") -> dict[str, Any]:
        url = f"{self.server}/api/search"
        _log_debug("[cloudsaver.search] request", {"url": url, "keyword": keyword, "lastMessageId": last_message_id})
        res = self.session.get(url, params={"keyword": keyword, "lastMessageId": last_message_id})
        data = res.json()
        _log_debug("[cloudsaver.search] response", {"status_code": res.status_code, "json": data})
        if data.get("success"):
            return {"success": True, "data": data.get("data") or []}
        return {"success": False, "message": data.get("message") or "CloudSaver 搜索失败"}

    def auto_login_search(self, keyword: str) -> dict[str, Any]:
        if not getattr(self, "token", None):
            r = self.login()
            if not r.get("success"):
                return r
            token = r.get("token") or ""
            search = self.search(keyword)
            if search.get("success"):
                search["new_token"] = token
            return search

        search = self.search(keyword)
        if search.get("success"):
            return search
        r = self.login()
        if not r.get("success"):
            return search
        token = r.get("token") or ""
        search = self.search(keyword)
        if search.get("success"):
            search["new_token"] = token
        return search

    def clean_search_results(self, search_results: Any, keyword: str | None = None) -> list[dict[str, Any]]:
        links: list[dict[str, Any]] = []
        if not isinstance(search_results, list):
            return links
        link_set: set[str] = set()
        keyword = str(keyword or "").strip()

        def _strip_html(text: str) -> str:
            if not text:
                return ""
            t = str(text).replace('<mark class="highlight">', "").replace("</mark>", "")
            return re.sub(r"<[^>]+>", "", t)

        def _title_contains_keyword(title: str) -> bool:
            if not keyword:
                return True
            title = (_strip_html(title) or "").strip()
            if match := re.search(r"(名称|标题)[：:]?(.*)", title, re.DOTALL):
                title = (match.group(2) or "").strip()
            title_norm = re.sub(r"\s+", "", title).lower()
            tokens = [t for t in re.split(r"\s+", keyword) if t]
            return all(re.sub(r"\s+", "", t).lower() in title_norm for t in tokens)

        enable_filter = os.getenv("CLOUDSAVER_TITLE_FILTER", "1").strip() != "0"

        for ch in search_results:
            if not isinstance(ch, dict):
                continue
            channel = ch.get("channel") or ch.get("name") or ""
            for item in (ch.get("list") or []):
                if not isinstance(item, dict):
                    continue
                if enable_filter and not _title_contains_keyword(str(item.get("title") or "")):
                    continue
                title = _strip_html(item.get("title") or "").strip() or ""
                if keyword and not _title_contains_keyword(title):
                    continue
                desc = _strip_html(item.get("desc") or item.get("content") or "").strip() or ""
                tm = item.get("datetime") or item.get("time") or ""
                if tm:
                    tm = _iso_to_cst(str(tm))
                cloud_links = item.get("cloudLinks") or item.get("cloud_links") or []
                if not isinstance(cloud_links, list):
                    continue
                for cl in cloud_links:
                    if not isinstance(cl, dict):
                        continue
                    url = str(cl.get("url") or cl.get("link") or "").strip()
                    if not url or url in link_set:
                        continue
                    drive = str(cl.get("cloudType") or cl.get("type") or "").lower()
                    if drive and drive not in SUPPORTED_CLOUD_TYPES:
                        continue
                    link_set.add(url)
                    links.append(
                        {
                            "shareurl": url,
                            "taskname": title,
                            "content": desc,
                            "datetime": tm,
                            "channel": str(channel),
                            "source": "CloudSaver",
                        }
                    )
        return links


class PanSouClient:
    _DEFAULT_TYPES = ("quark", "123", "115", "uc", "tianyi", "aliyun", "xunlei", "baidu")
    _GROUP_KEYS = {
        "115": ("115", "pan115", "cloud115"),
        "123": ("123", "123pan", "pan123"),
        "tianyi": ("tianyi", "cloud189"),
        "baidu": ("baidu", "baidupan", "baiduPan"),
    }

    def __init__(self, server: str):
        self.server = server.rstrip("/")
        self.session = requests.Session()

    def search_batches(
        self, keyword: str, refresh: bool = False, *, drive_type: str | None = None,
        aggregate: bool = False, recheck_delay_seconds: int = PANSOU_RECHECK_DEFAULT,
        cancelled: threading.Event | None = None,
    ) -> Iterator[list[dict[str, Any]]]:
        cloud_type = _pansou_cloud_type(drive_type)
        if aggregate and (not cloud_type or cloud_type == '115'):
            return
        if cloud_type:
            drives = (cloud_type,)
        else:
            drives = self._DEFAULT_TYPES
        params = {
            "kw": keyword,
            "cloud_types": ",".join(drives),
            "res": "merge",
            "ext": json.dumps({"referer": "https://dm.xueximeng.com"}, separators=(",", ":")),
        }
        # Reserve the follow-up within the UI's 60-second request timeout.
        delays = (0, recheck_delay_seconds) if recheck_delay_seconds else (0,)
        first_budget = min(45, 55 - recheck_delay_seconds - 8)
        seen: set[str] = set()
        for delay in delays:
            if cancelled is not None:
                if cancelled.wait(delay):
                    return
            elif delay:
                time.sleep(delay)
            budget = 8 if delay else first_budget
            connect = min(5, budget / 2)
            try:
                response = self.session.get(
                    f"{self.server}/api/search",
                    params={**params, "refresh": "true" if refresh and not delay else "false"},
                    timeout=(connect, budget - connect),
                )
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict) or data.get("code", 0) != 0:
                    break
                payload = data.get("data", data)
                merged = payload.get("merged_by_type") if isinstance(payload, dict) else None
                if not isinstance(merged, dict):
                    break
            except (requests.RequestException, ValueError):
                break
            items = [
                item
                for drive in drives
                for key in self._GROUP_KEYS.get(drive, (drive,))
                if isinstance(merged.get(key), list)
                for item in merged[key]
            ]
            batch = [row for row in self.format_search_results(items) if row["shareurl"] not in seen]
            seen.update(row["shareurl"] for row in batch)
            yield batch

    def format_search_results(self, search_results: Any) -> list[dict[str, Any]]:
        import re

        if not isinstance(search_results, list):
            return []
        # 以第一处「简介/介绍/描述」标记切分标题与正文（原先的正则可选分组恒为空，标题永远取不到）
        split_pattern = r"[【\[]?(?:简介|介绍|描述)[】\]]?[:：]?"
        out: list[dict[str, Any]] = []
        link_set: set[str] = set()
        for item in search_results:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not url or url in link_set:
                continue
            note = str(item.get("note") or "")
            tm = str(item.get("datetime") or "")
            if tm:
                tm = _iso_to_cst(tm)
            parts = re.split(split_pattern, note, maxsplit=1)
            title = (parts[0] or "").strip()
            content = (parts[1] or "").strip() if len(parts) > 1 else ""
            link_set.add(url)
            out.append(
                {
                    "shareurl": url,
                    "taskname": title,
                    "content": content,
                    "datetime": tm,
                    "channel": str(item.get("source") or ""),
                    "source": "PanSou",
                }
            )
        return out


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
    """过滤屏蔽分享者的结果"""
    from app.models.system_setting import SystemSetting
    
    # 获取屏蔽分享者列表
    blocked_setting = db.query(SystemSetting).filter(SystemSetting.key == "blocked_sharers").first()
    if not blocked_setting or not blocked_setting.value.strip():
        return suggestions
    
    blocked_sharers = [
        name.strip() 
        for name in blocked_setting.value.split("|") 
        if name.strip()
    ]
    
    if not blocked_sharers:
        return suggestions
    
    # 过滤掉匹配屏蔽列表的结果
    filtered = []
    for item in suggestions:
        author_name = str(item.get("share_author_name") or "").strip()
        if not author_name or author_name not in blocked_sharers:
            filtered.append(item)
    
    return filtered


def fetch_task_suggestions(
    db: Session,
    keyword: str,
    deep: int,
    *,
    filter_invalid: bool = True,
    drive_type: str | None = None,
    aggregate: bool = False,
    search_filter: str = "",
    search_exclude: str = "",
    search_date_from: str = "",
    search_filter_mode: str = "",
    search_exclude_mode: str = "",
    on_batch: Callable[[list[dict[str, Any]], str | None], None] | None = None,
    cancelled: threading.Event | None = None,
) -> tuple[list[dict[str, Any]], bool, str | None]:
    keyword = str(keyword or "").strip()
    if len(keyword) < 2:
        return ([], False, None)
    deep = deep or 0
    dt_filter = _normalize_drive_type(drive_type)
    if dt_filter == '__aggregate_drama__' or (aggregate and (dt_filter == '115' or not _pansou_cloud_type(dt_filter))):
        return ([], False, '请先选择资源账号')
    filter_keywords = [kw.strip().lower() for kw in str(search_filter or "").split("|") if kw.strip()]
    exclude_keywords = [kw.strip().lower() for kw in str(search_exclude or "").split("|") if kw.strip()]
    date_from = str(search_date_from or "").strip()
    filter_mode = str(search_filter_mode or "all").strip().lower()  # all / any
    exclude_mode = str(search_exclude_mode or "any").strip().lower()  # all / any

    rows = ensure_default_sources(db)
    cfg_ps = _loads(rows["pansou"].config_json or "")
    recheck_delay = _pansou_recheck_delay(cfg_ps)
    cfg_cs = _loads(rows["cloudsaver"].config_json or "")
    cs_enabled = bool(rows['cloudsaver'].enabled)
    server = str(cfg_ps.get('server') or '').strip() if rows['pansou'].enabled else ''
    cache_key = (keyword.lower(), deep, dt_filter, recheck_delay, server, cs_enabled,
                 cfg_cs.get('server') if cs_enabled else None, cfg_cs.get('username') if cs_enabled else None)

    def cs_search():
        try:
            server = str(cfg_cs.get("server") or "").strip()
            username = str(cfg_cs.get("username") or "").strip()
            password = str(cfg_cs.get("password") or "")
            token = str(cfg_cs.get("token") or "")
            if not (server and username and password):
                return None
            cs = CloudSaverClient(server)
            cs.set_auth(username=username, password=password, token=token)
            search = cs.auto_login_search(keyword.lower())
            if not search.get("success"):
                return None
            new_token = search.get("new_token") or None
            _log_debug("[cloudsaver.search] raw_data", search.get("data"))
            results = cs.clean_search_results(search.get("data"), keyword=keyword.lower())
            _log_debug("[cloudsaver.search] cleaned_results", {"count": len(results), "items": results[:20]})
            return (results, new_token)
        except Exception:
            return None

    def filter_batch(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str | None]:
        return _filter_suggestions(
            db, items, keyword=keyword, dt_filter=dt_filter,
            filter_invalid=filter_invalid, filter_keywords=filter_keywords, exclude_keywords=exclude_keywords,
            filter_mode=filter_mode, exclude_mode=exclude_mode, date_from=date_from,
        )

    search_results: list[dict[str, Any]] = []
    new_token: str | None = None
    seen: set[str] = set()
    messages: list[str] = []

    def deliver(batch):
        if cancelled and cancelled.is_set():
            return
        items = [dict(x) for x in batch]
        if not on_batch:
            search_results.extend(items)
            return
        fresh = [x for x in items if str(x.get('shareurl') or '').strip() not in seen]
        seen.update(str(x.get('shareurl') or '').strip() for x in fresh)
        filtered, msg = filter_batch(fresh) if fresh else ([], None)
        search_results.extend(filtered)
        if msg and msg not in messages:
            messages.append(msg)
        on_batch(filtered, msg)

    _update_search_cache_ttl()
    with _search_cache_lock:
        cached = _search_cache.get(cache_key)
        if cached is None:
            flight = _search_flights.get(cache_key)
            leader = flight is None or flight.is_set()
            if leader:
                flight = _search_flights[cache_key] = _SearchFlight(cancelled)
            else:
                flight.clients.append(cancelled)

    if cached is not None:
        for batch in cached:
            deliver(batch)
    elif not leader:
        flight.follow(cancelled, deliver)
    else:
        complete = False
        try:
            failed = False
            with ThreadPoolExecutor(max_workers=2) as executor:
                cs_future = executor.submit(cs_search) if cs_enabled else None
                pending = {cs_future} if cs_future else set()
                if server:
                    batches = PanSouClient(server).search_batches(
                        keyword.lower(), refresh=deep == 1, drive_type=dt_filter,
                        aggregate=aggregate, recheck_delay_seconds=recheck_delay, cancelled=flight,
                    )
                    first = executor.submit(next, batches, None)
                    pending.add(first)
                while pending and not flight.is_set():
                    done, pending = wait(pending, return_when=FIRST_COMPLETED)
                    for fut in done:
                        if fut.exception() is not None or fut.result() is None:
                            failed = True
                            continue
                        if fut is cs_future:
                            items, new_token = fut.result()
                        else:
                            items = fut.result()
                            if fut is first and recheck_delay:
                                pending.add(executor.submit(next, batches, None))
                        items = [x for x in items if isinstance(x, dict)]
                        with _search_cache_lock:
                            flight.batches.append(items)
                            _search_cache_lock.notify_all()
                        deliver(items)
            complete = not failed and not flight.is_set()
        finally:
            with _search_cache_lock:
                if _search_flights.get(cache_key) is flight:
                    del _search_flights[cache_key]
                    if complete:
                        _search_cache[cache_key] = tuple(flight.batches)
                flight.done = True
                _search_cache_lock.notify_all()

    if new_token:
        cfg_cs["token"] = new_token
        rows["cloudsaver"].config_json = _dumps(cfg_cs)
        db.flush()
    if on_batch:
        filtered, message = search_results, "; ".join(messages) or None
    else:
        filtered, message = filter_batch(search_results)
    return (filtered, bool(new_token), message)


def _filter_suggestions(
    db: Session, search_results: list[dict[str, Any]], *, keyword: str,
    dt_filter: str | None, filter_invalid: bool,
    filter_keywords: list[str], exclude_keywords: list[str],
    filter_mode: str, exclude_mode: str, date_from: str,
) -> tuple[list[dict[str, Any]], str | None]:

    results: list[dict[str, Any]] = []
    link_set: set[str] = set()

    def _sort_key(x: dict[str, Any]) -> str:
        v = x.get("datetime")
        return str(v or "")

    search_results.sort(key=_sort_key, reverse=True)
    for item in search_results:
        url = str(item.get("shareurl") or "").strip()
        if not url or url in link_set:
            continue
        link_set.add(url)
        results.append(item)

    # 上游会返回模糊相关结果：按搜索词把标题不含关键词的条目挡掉（RESOURCE_SEARCH_KEYWORD_FILTER=0 可关闭）
    keyword_removed = 0
    if os.getenv("RESOURCE_SEARCH_KEYWORD_FILTER", "1").strip() != "0":
        before_count = len(results)
        results = [
            item
            for item in results
            if _title_contains_keyword(str(item.get("taskname") or item.get("content") or ""), keyword)
            and _keyword_boundary_ok(str(item.get("taskname") or item.get("content") or ""), keyword)
        ]
        keyword_removed = before_count - len(results)

    enabled_drive_types = set(
        str(x or "").strip()
        for x in db.execute(
            select(DriveAccount.drive_type).where(DriveAccount.enabled.is_(True), DriveAccount.runtime_status == "active")
        )
        .scalars()
        .all()
    )
    enabled_drive_types = {_normalize_drive_type(x) for x in enabled_drive_types}
    enabled_drive_types = {x for x in enabled_drive_types if x}
    if not enabled_drive_types:
        return ([], "没有可用的网盘账号（enabled=true 且 runtime_status=active），已隐藏不支持的资源")
    if dt_filter and dt_filter not in enabled_drive_types:
        return ([], f"指定网盘类型没有可用账号：{dt_filter}")

    filtered: list[dict[str, Any]] = []
    removed_by_accounts = 0
    removed_by_drive_type = 0
    for item in results:
        url = str(item.get("shareurl") or "").strip()
        if not url:
            continue
        dt = AdapterRegistry.detect_drive_type(url)
        if not dt or str(dt) not in enabled_drive_types:
            removed_by_accounts += 1
            continue
        if dt_filter and str(dt) != dt_filter:
            removed_by_drive_type += 1
            continue
        name = item.get("taskname") if item.get("taskname") else item.get("content", "")
        item['taskname'] = name
        filtered.append(item)

    message = None
    msg_parts: list[str] = []
    if keyword_removed:
        msg_parts.append(f"已过滤不含关键词：{keyword_removed} 条")
    if dt_filter:
        msg_parts.append(f"已限定网盘类型：{dt_filter}")
    elif removed_by_accounts:
        msg_parts.append(f"已按可用网盘账号过滤：{', '.join(sorted(enabled_drive_types))}")
    if msg_parts:
        message = "; ".join(msg_parts)

    if filter_invalid:
        invalid = list_invalid_shareurls(db, shareurls=[str(x.get("shareurl") or "").strip() for x in filtered])
        if invalid:
            filtered = [x for x in filtered if str(x.get("shareurl") or "").strip() not in invalid]
            extra = f"已过滤失效链接：{len(invalid)}"
            message = f"{message}; {extra}" if message else extra

    # 搜索筛选词过滤
    if filter_keywords:
        before_count = len(filtered)
        if filter_mode == "any":
            filtered = [
                item for item in filtered
                if any(kw in str(item.get("taskname") or "").lower() for kw in filter_keywords)
            ]
        else:
            filtered = [
                item for item in filtered
                if all(kw in str(item.get("taskname") or "").lower() for kw in filter_keywords)
            ]
        removed = before_count - len(filtered)
        if removed:
            extra = f"筛选词过滤：{removed} 条"
            message = f"{message}; {extra}" if message else extra

    # 搜索排除词过滤
    if exclude_keywords:
        before_count = len(filtered)
        if exclude_mode == "all":
            filtered = [
                item for item in filtered
                if not all(kw in str(item.get("taskname") or "").lower() for kw in exclude_keywords)
            ]
        else:
            filtered = [
                item for item in filtered
                if not any(kw in str(item.get("taskname") or "").lower() for kw in exclude_keywords)
            ]
        removed = before_count - len(filtered)
        if removed:
            extra = f"排除词过滤：{removed} 条"
            message = f"{message}; {extra}" if message else extra

    # 时间过滤：过滤掉早于指定日期的搜索结果（没有时间的条目保留）
    if date_from:
        before_count = len(filtered)
        filtered = [
            item for item in filtered
            if not str(item.get("datetime") or "").strip() or str(item.get("datetime") or "").strip() >= date_from
        ]
        removed = before_count - len(filtered)
        if removed:
            extra = f"时间过滤：{removed} 条"
            message = f"{message}; {extra}" if message else extra

    return filtered, message
