"""Shared eligibility rules for a share, its directory tree and individual files."""
from __future__ import annotations

import re
from bisect import bisect_right
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, time
from threading import Lock
from typing import Any, Callable
from unicodedata import normalize
from zoneinfo import ZoneInfo

from app.services.drama_sizes import size_levels
from app.services.year_filter import active_filter_year, share_path_year_reason, year_allowed

Item = dict[str, Any]
ReadDirectory = Callable[[str, bool], Item | None]
ROOTS = {"", "0", "/", "root"}
BEIJING = ZoneInfo('Asia/Shanghai')
_DATE_SEP = r'(?:\s*[-‐‑–—_./、,·。]+\s*|\s+)'
_NAME_DATE = re.compile(
    r'^\s*[\[({【〔「『《〈〖]*\s*((?:19|20)[0-9]{2})'
    r'(?:([0-9]{2})([0-9]{2})([0-9]{4}(?:[0-9]{2})?)?'
    rf'|(?:\s*年\s*|{_DATE_SEP})([0-9]{{1,2}})(?:\s*月\s*|{_DATE_SEP})([0-9]{{1,2}}))'
    r'(?!\d)'
)


class ShareDirectoryCache:
    """Unfiltered source listings owned by one execution, including its continuations."""

    def __init__(self):
        self._listings = {}
        self._locks = {}
        self._guard = Lock()

    def reader(self, adapter, share_id, passcode, fetch: ReadDirectory, *, log=None) -> ReadDirectory:
        scope = (adapter.DRIVE_TYPE, adapter.account_name, str(share_id), str(passcode or ''))
        reported = False

        def read(fid: str, full: bool):
            nonlocal reported
            key = (*scope, str(fid or ''))
            with self._guard:
                lock = self._locks.setdefault(key, Lock())
            # Validation can check different URLs for the same directory concurrently.
            with lock:
                cached = self._listings.get(key)
                if cached and (not full or cached[0]):
                    if log and not reported:
                        log('命中分享目录缓存，复用文件信息进行筛选')
                        reported = True
                    return cached[1]
                data = fetch(fid, full)
                if isinstance(data, dict) and isinstance(data.get('list'), list):
                    # Selection can span multiple share sessions. Never cache transfer credentials.
                    data = {
                        'list': [source_item(row) for row in data['list'] if isinstance(row, dict)],
                        'full_path': data.get('full_path'),
                        'resolved_pdir_fid': data.get('resolved_pdir_fid'),
                    }
                    self._listings[key] = (full, data)
                return data

        return read


def is_dir(payload: dict) -> bool:
    if payload.get("is_dir") is not None:
        return bool(payload.get("is_dir"))
    if payload.get("isdir") is not None:
        return str(payload.get("isdir")) in ("1", "true", "True")
    if payload.get("dir") is not None:
        return bool(payload.get("dir"))
    if payload.get("kind") in ("folder", "dir", "directory"):
        return True
    if payload.get("kind") in ("file",):
        return False
    if payload.get("type") in ("folder", "dir"):
        return True
    if payload.get("type") in ("file",):
        return False
    if payload.get("file_type") is not None:
        value = str(payload.get("file_type"))
        if value in ("0", "dir", "folder"):
            return True
        if value in ("1", "file"):
            return False
    return False


def item_name(payload: dict) -> str:
    return str(
        payload.get("file_name")
        or payload.get("server_filename")
        or payload.get("fileName")
        or payload.get("name")
        or payload.get("title")
        or payload.get("fid")
        or payload.get("fs_id")
        or ""
    )


def item_fid(payload: dict) -> str:
    return str(payload.get("fid") or payload.get("fs_id") or payload.get("file_id") or payload.get("id") or payload.get("fileId") or "")


def updated_at(payload: dict):
    return payload.get("updated_at") or payload.get("update_time") or payload.get("mtime") or payload.get("modified_at")


def item_size(payload: dict) -> int | None:
    if payload.get("size") is None:
        return None
    try:
        return int(payload.get("size"))
    except (TypeError, ValueError):
        return None


def source_item(raw: Item) -> Item:
    return dict(fid=item_fid(raw), file_name=item_name(raw), dir=is_dir(raw),
                size=item_size(raw), updated_at=updated_at(raw))


def _keywords(value: Any) -> tuple[str, ...]:
    return tuple(w.strip().lower() for w in str(value or "").split("|") if w.strip())


def _matches(name: str, words: tuple[str, ...], mode: str) -> bool:
    check = any if mode == "any" else all
    return bool(words) and check(w in name for w in words)


def timestamp(value: Any) -> float:
    try:
        number = float(value)
        return number / 1000 if number > 1e12 else number
    except (ValueError, TypeError):
        try:
            dt = datetime.fromisoformat(str(value).strip().replace('Z', '+00:00'))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=BEIJING)
            return dt.timestamp()
        except (ValueError, OSError, OverflowError):
            return 0


def beijing_file_date(value: Any) -> str:
    ts = timestamp(value)
    try:
        return datetime.fromtimestamp(ts, BEIJING).date().isoformat() if ts > 0 else ''
    except (ValueError, OSError, OverflowError):
        return ''


def _too_old(value: Any, minimum: str) -> bool:
    day = beijing_file_date(value) if minimum and value else ''
    return bool(day and day < minimum)


def filename_date(name: str) -> date | None:
    match = _NAME_DATE.match(normalize('NFKC', name))
    if not match:
        return None
    year, mm, dd, clock, month, day = match.groups()
    try:
        # Only accept longer digit runs if the suffix is a valid HHMM or HHMMSS.
        if clock:
            time.fromisoformat(clock)
        return date(int(year), int(mm or month), int(dd or day))
    except ValueError:
        return None


@dataclass(frozen=True, slots=True)
class Folder:
    matched: bool = False
    priority: bool = False
    blocked: str = ""
    expired: bool = False
    wrong_year: bool = False
    name: str = ''

    @property
    def local_skip(self) -> str:
        if self.expired:
            return '本层早于文件夹时间过滤'
        return '' if self.matched else '本层未命中文件夹筛选词'


@dataclass(slots=True)
class FileGroup:
    fid: str
    priority: bool
    files: list[Item]
    name: str = ''


class ShareFilters:
    def __init__(self, options: Item):
        self.year = active_filter_year(options)
        self.levels = size_levels(options.get('min_size'))
        self.thresholds = tuple(self.levels)
        self.minimum = self.thresholds[0] if self.thresholds else 0
        self.file_date = str(options.get('file_min_date') or '').strip()
        minimum = str(options.get('filename_min_date') or '').strip()
        try:
            self.filename_min_date = date.fromisoformat(minimum) if minimum else None
        except ValueError:
            self.filename_min_date = None
        self.dir_date = str(options.get('dir_min_date') or '').strip()
        self.excluded = _keywords(options.get('filter_words'))
        self.required = _keywords(options.get('file_filter'))
        self.file_mode = options.get('file_filter_mode') or 'all'
        self.exclude = _keywords(options.get('folder_exclude'))
        self.include = _keywords(options.get('folder_filter'))
        self.priority = _keywords(options.get('folder_priority'))
        self.exclude_mode = options.get('folder_exclude_mode') or 'any'
        self.include_mode = options.get('folder_filter_mode') or 'all'
        self.priority_mode = options.get('folder_priority_mode') or 'all'
        self.needs_path = bool(self.year or self.exclude or self.include or self.priority or self.dir_date)

    def child(self, parent: Folder, name: str, updated_at: Any) -> Folder:
        if parent.blocked:
            return parent
        if not year_allowed(name, self.year):
            return Folder(blocked=f'文件夹年份不符：{name}（目标 {self.year}）', wrong_year=True)
        text = name.lower()
        if _matches(text, self.exclude, self.exclude_mode):
            return Folder(blocked=f'命中文件夹过滤词：{name}')
        matched = parent.matched or not self.include or _matches(text, self.include, self.include_mode)
        priority = parent.priority or _matches(text, self.priority, self.priority_mode)
        return Folder(matched, priority, expired=_too_old(updated_at, self.dir_date), name=name)

    def tier(self, item: Item) -> int:
        return bisect_right(self.thresholds, item.get('size') or 0)

    def tier_label(self, tier: int) -> str:
        return self.levels[self.thresholds[tier - 1]] if tier else ''

    def file_flag(self, item: Item) -> str | None:
        name = item['file_name'].lower()
        if not year_allowed(name, self.year):
            return 'filtered_by_year'
        if self.minimum and (item.get('size') or 0) < self.minimum:
            return 'filtered_by_size'
        if _matches(name, self.excluded, 'any'):
            return 'filtered_by_keyword'
        if self.required and not _matches(name, self.required, self.file_mode):
            return 'filtered_by_file_filter'
        if _too_old(item.get('updated_at'), self.file_date):
            return 'filtered_by_file_date'
        if self.filename_min_date:
            day = filename_date(name)
            if day and day < self.filename_min_date:
                return 'filtered_by_filename_date'
        return None

    def start(self, read: ReadDirectory, fid: str) -> tuple[Item, Folder]:
        data = read(fid, self.needs_path and fid not in ROOTS)
        if data is None:
            return {}, Folder(blocked='无法读取指定分享目录')
        resolved = str(data.get('resolved_pdir_fid') or fid)
        root = self.child(Folder(), '', None)
        if not self.needs_path or resolved in ROOTS:
            return data, root
        path = [p for p in data.get('full_path') or [] if isinstance(p, dict) and (p.get('file_name') or p.get('name')) not in (None, '', '/')]
        if resolved.startswith('/') and not path:
            path = [{'file_name': name} for name in resolved.split('/') if name]
        if not path:
            found = self._locate(read, resolved, [])
            if found:
                return data, found
        reason = share_path_year_reason(data, resolved, self.year)
        if reason:
            return data, Folder(blocked=reason, wrong_year=True)
        if not path:
            return data, Folder(blocked='无法确认分享目录路径，请重新选择目录')
        folder = root
        for entry in path:
            folder = self.child(folder, item_name(entry), updated_at(entry))
            if folder.blocked:
                return data, folder
        if self.dir_date and not updated_at(path[-1]):
            # Full paths often omit timestamps. Only the selected level needs a date.
            parent = item_fid(path[-2]) if len(path) > 1 else ''
            if parent or len(path) == 1:
                for entry in (read(parent, False) or {}).get('list') or []:
                    if isinstance(entry, dict) and is_dir(entry) and item_fid(entry) == resolved:
                        return data, self.child(folder, item_name(entry), updated_at(entry))
            else:
                folder = self._locate(read, resolved, path) or folder
        return data, folder

    def _locate(self, read: ReadDirectory, target: str, path: list[Item]) -> Folder | None:
        queue = deque([('', self.child(Folder(), '', None), 0)])
        visited = set(ROOTS)
        while queue:
            fid, parent, depth = queue.popleft()
            for item in (read(fid, False) or {}).get('list') or []:
                if not isinstance(item, dict) or not is_dir(item):
                    continue
                key = item_fid(item)
                if key in visited:
                    continue
                visited.add(key)
                folder = self.child(parent, item_name(item), updated_at(item))
                if key == target:
                    return folder
                if folder.blocked:
                    continue
                if path and (depth >= len(path) - 1 or item_name(item) != item_name(path[depth])):
                    continue
                queue.append((key, folder, depth + 1))
        return None

    def _walk(self, read, start_fid, data, root, *, preview=False):
        first = str(data.get('resolved_pdir_fid') or start_fid)
        visited = ROOTS | {start_fid, first}
        pending = deque([(first, root, '')])
        while pending:
            fid, folder, branch = pending.popleft()
            if preview and folder.priority:
                yield fid, folder, branch, []
                continue
            listing = data if fid == first else read(fid, False)
            rows = (listing or {}).get('list') or []
            # Directory membership, including an empty match, precedes all file-level decisions.
            yield fid, folder, branch, rows
            for raw in rows:
                if not isinstance(raw, dict) or not is_dir(raw):
                    continue
                key, name = item_fid(raw), item_name(raw)
                if not key or not name or key in visited:
                    continue
                visited.add(key)
                child = self.child(folder, name, updated_at(raw))
                if not child.blocked:
                    pending.append((key, child, branch or key))

    def priority_branches(self, read: ReadDirectory, fid: str, data: Item, folder: Folder) -> set[str]:
        if not self.priority or folder.blocked or folder.priority:
            return set()
        return {branch for _, child, branch, _ in self._walk(read, fid, data, folder, preview=True)
                if child.priority}

    def collect(self, read: ReadDirectory, start_fid: str, *, log=None, stats=None) -> list[FileGroup]:
        data, root = self.start(read, start_fid)
        if root.blocked:
            if log:
                log(root.blocked)
            return []
        locked = False
        eligible = []
        for fid, folder, _, rows in self._walk(read, start_fid, data, root):
            if folder.priority and not locked:
                locked = True
                eligible.clear()
                if log:
                    log('命中文件夹优先级，仅使用本分享内的优先目录及其子目录')
            if stats is not None and folder.expired:
                stats['skip_old_dir'] = stats.get('skip_old_dir', 0) + 1
            if rows and not folder.local_skip and (not locked or folder.priority):
                eligible.append((fid, folder.name, rows))

        groups = []
        for fid, name, rows in eligible:
            files = []
            for raw in rows:
                if not isinstance(raw, dict) or is_dir(raw):
                    continue
                item = source_item(raw)
                if item['fid'] and item['file_name'] and not self.file_flag(item):
                    files.append(item)
            if files:
                groups.append(FileGroup(fid, locked, files, name or ('根目录' if fid in ROOTS else '指定目录')))
        return groups
