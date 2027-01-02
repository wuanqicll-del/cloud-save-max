from __future__ import annotations

import os
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.extensions.runtime.adapter_registry import AdapterRegistry
from app.models.drive_account import DriveAccount
from app.services.shares.invalid_links import list_invalid_shareurls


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


def keyword_tokens(keyword: str | list[str]) -> list[str]:
    return keyword if isinstance(keyword, list) else str(keyword or "").lower().split()


def _keyword_boundary_ok(title: str, keyword: str | list[str]) -> bool:
    """标题里的搜索词是否独立出现；左右任意一边是普通中文即视为被包在别的词里。"""
    text = str(title or "").lower()
    return all(_token_boundary_ok(text, token) for token in keyword_tokens(keyword))


def title_contains_keyword(title: str, keyword: str | list[str]) -> bool:
    """标题是否命中搜索词：忽略大小写与空白，多个词要求全部命中。

    上游搜索（pansou 等）会返回模糊相关结果，需要用它把“不带搜索词”的条目挡掉。
    """
    text = "".join(str(title or "").split()).lower()
    return all(token in text for token in keyword_tokens(keyword))


_DRIVE_ALIASES = {
    "pan115": "115", "cloud115": "115", "pan123": "123pan",
    "tianyi": "cloud189", "baidupan": "baidu",
}


def normalize_drive_type(value: str | None) -> str | None:
    key = str(value or "").strip().lower()
    return _DRIVE_ALIASES.get(key, key) or None


def filter_suggestions(
    db: Session, search_results: list[dict[str, Any]], *, keyword: str,
    dt_filter: str | None, filter_invalid: bool,
    filter_keywords: list[str], exclude_keywords: list[str],
    filter_mode: str, exclude_mode: str, date_from: str,
    stats: dict[str, int] | None = None,
) -> tuple[list[dict[str, Any]], str | None]:

    link_set: set[str] = set()
    results: list[dict[str, Any]] = []
    tokens = keyword_tokens(keyword) if os.getenv("RESOURCE_SEARCH_KEYWORD_FILTER", "1").strip() != "0" else []
    keyword_removed = 0

    def _sort_key(x: dict[str, Any]) -> str:
        v = x.get("datetime")
        return str(v or "")

    search_results.sort(key=_sort_key, reverse=True)
    for item in search_results:
        url = str(item.get("shareurl") or "").strip()
        if not url or url in link_set:
            continue
        link_set.add(url)
        if tokens:
            title = str(item.get("taskname") or item.get("content") or "")
            if not title_contains_keyword(title, tokens) or not _keyword_boundary_ok(title, tokens):
                keyword_removed += 1
                continue
        results.append(item)

    # Count a unique URL only at the first filter that rejects it.
    if stats is not None:
        stats.update(total=len(link_set), keyword=keyword_removed)
    active_types = db.scalars(select(DriveAccount.drive_type).where(
        DriveAccount.enabled.is_(True), DriveAccount.runtime_status == "active"
    ))
    enabled_drive_types = {drive for value in active_types if (drive := normalize_drive_type(value))}
    if not enabled_drive_types or (dt_filter and dt_filter not in enabled_drive_types):
        if stats is not None:
            stats['account'] = len(results)
            return [], '所选网盘没有可用账号' if dt_filter else '没有可用的网盘账号'
        if not enabled_drive_types:
            return ([], "没有可用的网盘账号（enabled=true 且 runtime_status=active），已隐藏不支持的资源")
        return ([], f"指定网盘类型没有可用账号：{dt_filter}")

    filtered: list[dict[str, Any]] = []
    removed_by_accounts = 0
    for item in results:
        url = str(item.get("shareurl") or "").strip()
        dt = AdapterRegistry.detect_drive_type(url)
        if not dt or str(dt) not in enabled_drive_types:
            removed_by_accounts += 1
            continue
        if dt_filter and str(dt) != dt_filter:
            continue
        item['taskname'] = item.get("taskname") or item.get("content", "")
        filtered.append(item)

    removed_by_drive = len(results) - removed_by_accounts - len(filtered)
    invalid_count = missed = excluded = outdated = 0
    if filter_invalid:
        invalid = list_invalid_shareurls(db, shareurls=[str(x.get("shareurl") or "").strip() for x in filtered])
        if invalid:
            before = len(filtered)
            filtered = [x for x in filtered if str(x.get("shareurl") or "").strip() not in invalid]
            invalid_count = before - len(filtered)

    if filter_keywords or exclude_keywords or date_from:
        include = any if filter_mode == "any" else all
        exclude = all if exclude_mode == "all" else any
        kept = []
        for item in filtered:
            if filter_keywords or exclude_keywords:
                title = str(item.get("taskname") or "").lower()
                if filter_keywords and not include(kw in title for kw in filter_keywords):
                    missed += 1
                    continue
                if exclude_keywords and exclude(kw in title for kw in exclude_keywords):
                    excluded += 1
                    continue
            if date_from and (stamp := str(item.get("datetime") or "").strip()) and stamp < date_from:
                outdated += 1
                continue
            kept.append(item)
        filtered = kept
    if stats is not None:
        stats.update(account=removed_by_accounts, drive=removed_by_drive, invalid=invalid_count,
                     include=missed, exclude=excluded, date=outdated)
        return filtered, None
    msg_parts: list[str] = []
    if keyword_removed:
        msg_parts.append(f"已过滤不含关键词：{keyword_removed} 条")
    if dt_filter:
        msg_parts.append(f"已限定网盘类型：{dt_filter}")
    elif removed_by_accounts:
        msg_parts.append(f"已按可用网盘账号过滤：{', '.join(sorted(enabled_drive_types))}")
    if invalid_count:
        msg_parts.append(f"已过滤失效链接：{invalid_count}")
    for label, count in (("筛选词", missed), ("排除词", excluded), ("时间", outdated)):
        if count:
            msg_parts.append(f"{label}过滤：{count} 条")
    return filtered, "; ".join(msg_parts) or None
