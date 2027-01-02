"""Drive filename policies for share previews, episode naming and saved progress."""
from __future__ import annotations

from os.path import splitext


VIDEO_EXTENSIONS = (
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v",
    ".ts", ".m2ts", ".mpg", ".mpeg", ".3gp", ".cas",
)
_SNAPSHOT_EXTENSIONS = frozenset(VIDEO_EXTENSIONS).difference({".mpg", ".mpeg", ".3gp"})


def is_preview_video(name: str) -> bool:
    """Require an explicit video suffix on the untrimmed share listing name."""
    try:
        _, ext = splitext(str(name or ""))
    except Exception:
        return False
    return ext.lower() in VIDEO_EXTENSIONS


def is_snapshot_video(name: str) -> bool:
    """Saved episodes may have no suffix; the progress reader trims names first."""
    base, ext = splitext(str(name or ""))
    return bool(base) and (not ext or ext.lower() in _SNAPSHOT_EXTENSIONS)
