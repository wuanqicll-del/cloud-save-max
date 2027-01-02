from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Iterator
from typing import Any

import requests

from .sources import PANSOU_RECHECK_DEFAULT
from .filters import keyword_tokens, title_contains_keyword, normalize_drive_type


EXTERNAL_TIMEOUT = (15, 200)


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


_PANSOU_TYPES = {
    "115": "115", "123pan": "123", "cloud189": "tianyi", "baidu": "baidu",
    "quark": "quark", "uc": "uc", "aliyun": "aliyun", "xunlei": "xunlei",
    "cloud139": "mobile", "guangya": "guangya",
}


def pansou_cloud_type(value: str | None) -> str | None:
    return _PANSOU_TYPES.get(normalize_drive_type(value))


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
        res = self.session.post(url, json={"username": self.username, "password": self.password}, timeout=EXTERNAL_TIMEOUT)
        data = res.json()
        if data.get("success"):
            token = ((data.get("data") or {}).get("token")) or ""
            self.token = token
            self.session.headers.update({"Authorization": f"Bearer {token}"})
            return {"success": True, "token": token}
        return {"success": False, "message": data.get("message") or "CloudSaver 登录失败"}

    def search(self, keyword: str, last_message_id: str = "") -> dict[str, Any]:
        url = f"{self.server}/api/search"
        res = self.session.get(url, params={"keyword": keyword, "lastMessageId": last_message_id})
        data = res.json()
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
        tokens = keyword_tokens(keyword)

        def _strip_html(text: str) -> str:
            if not text:
                return ""
            t = str(text).replace('<mark class="highlight">', "").replace("</mark>", "")
            return re.sub(r"<[^>]+>", "", t)

        def matches_title(title: str) -> bool:
            if match := re.search(r"(名称|标题)[：:]?(.*)", title, re.DOTALL):
                title = (match.group(2) or "").strip()
            return title_contains_keyword(title, tokens)

        enable_filter = os.getenv("CLOUDSAVER_TITLE_FILTER", "1").strip() != "0"

        for ch in search_results:
            if not isinstance(ch, dict):
                continue
            channel = ch.get("channel") or ch.get("name") or ""
            for item in (ch.get("list") or []):
                if not isinstance(item, dict):
                    continue
                title = _strip_html(item.get("title") or "").strip()
                if tokens:
                    if enable_filter and not matches_title(title):
                        continue
                    # A second pass can expose nested markup in upstream titles.
                    clean = _strip_html(title).strip() if "<" in title else title
                    if (not enable_filter or clean != title) and not matches_title(clean):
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
        self.has_pending_sources = False

    def search_batches(
        self, keyword: str, refresh: bool = False, *, drive_type: str | None = None,
        aggregate: bool = False, recheck_delay_seconds: int = PANSOU_RECHECK_DEFAULT,
        cancelled: threading.Event | None = None,
    ) -> Iterator[list[dict[str, Any]]]:
        cloud_type = pansou_cloud_type(drive_type)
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
                # PanSou may omit an empty map, including while sources are still running.
                if (merged is None and isinstance(payload, dict)
                        and type(data.get("code")) is int and data["code"] == 0
                        and type(payload.get("total")) is int and payload["total"] == 0):
                    merged = {}
                if not isinstance(merged, dict):
                    break
                if not merged:
                    sources = payload.get("sources")
                    failed_states = ("failed", "timed_out", "unreachable", "overloaded")
                    if isinstance(sources, dict) and sources and all(
                        isinstance(source, dict) and source.get("state") in failed_states
                        for source in sources.values()
                    ):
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
            pending = payload.get("pending_sources")
            self.has_pending_sources = type(pending) is int and pending > 0
            yield batch

    def format_search_results(self, search_results: Any) -> list[dict[str, Any]]:
        if not isinstance(search_results, list):
            return []
        split_pattern = re.compile(r"[【\[]?(?:简介|介绍|描述)[】\]]?[:：]?")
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
            parts = split_pattern.split(note, maxsplit=1)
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
