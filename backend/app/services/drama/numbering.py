"""Episode identifiers shared by rules, TMDB, progress snapshots and transfer plans."""
from __future__ import annotations

import re
from typing import Any

from app.services.drives.video import VIDEO_EXTENSIONS


_RE_SEASON_EPISODE = re.compile(r"\bS(\d{1,3})E(\d{1,4})\b", re.IGNORECASE)
_RE_EPISODE_ONLY = re.compile(r"\b(?:E(?:P(?:ISODE)?)?|第)\s*0*(\d{1,4})\s*(?:集)?\b", re.IGNORECASE)
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS + (".zip",)
_STANDARD = re.compile(r"(?<![A-Za-z0-9])S(\d{1,3})E(\d{1,4})(?![A-Za-z0-9])", re.IGNORECASE)
_CN_DIGITS = {"零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def chinese_number(text: str) -> int | None:
    if not text:
        return None
    total = 0
    current = 0
    for ch in text:
        if ch in _CN_DIGITS:
            current = _CN_DIGITS[ch]
        elif ch == "十":
            current = (current or 1) * 10
            total += current
            current = 0
        elif ch == "百":
            current = (current or 1) * 100
            total += current
            current = 0
        elif ch == "两":
            current = 2
        else:
            return None
    return total + current


def standard_episode(name: str) -> tuple[int, int] | None:
    match = _STANDARD.search(name)
    return (int(match[1]), int(match[2])) if match else None


def protected_episode(name: str, mr: Any) -> tuple[int, int] | None:
    if getattr(mr, '_aggregate', False) or is_video_file(name):
        return standard_episode(name)
    return None


def extract_episode(file_name: str, *, mr: Any = None) -> tuple[int | None, int | None]:
    """Prefer the source season and episode over numbers inferred by a rule."""
    text = str(file_name or "").strip()
    if not text:
        return None, None
    if key := protected_episode(text, mr):
        return key
    if mr is None:
        return None, None
    resolved_pattern = str(getattr(mr, "_resolved_pattern", "") or "").strip()
    resolved_replace = str(getattr(mr, "_resolved_replace", "") or "").strip()
    if not resolved_pattern and not resolved_replace:
        return None, None
    renamed = mr.sub(resolved_pattern, resolved_replace, text)
    return rendered_episode(renamed)


def rendered_episode(renamed: str) -> tuple[int | None, int | None]:
    if match := _RE_SEASON_EPISODE.search(renamed):
        return int(match.group(1)), int(match.group(2))
    if match := _RE_EPISODE_ONLY.search(renamed):
        return None, int(match.group(1))
    return None, None


def is_video_file(file_name: str) -> bool:
    """Episode naming also accepts archives and suffix-only names after trimming."""
    return str(file_name or "").strip().lower().endswith(MEDIA_EXTENSIONS)
