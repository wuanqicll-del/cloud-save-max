"""Resolve names locally, then choose a contiguous episode plan across shares."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any

from app.services.drama_filters import FileGroup, Item, ShareFilters, timestamp


_RE_SEASON_EPISODE = re.compile(r"\bS(\d{1,3})E(\d{1,4})\b", re.IGNORECASE)
_RE_EPISODE_ONLY = re.compile(r"\b(?:E(?:P(?:ISODE)?)?|第)\s*0*(\d{1,4})\s*(?:集)?\b", re.IGNORECASE)
_VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".ts", ".m2ts", ".mpg", ".mpeg", ".3gp", ".cas"}
_ARCHIVE_EXTS = {".zip"}
_MEDIA_EXTS = _VIDEO_EXTS | _ARCHIVE_EXTS
_STANDARD = re.compile(r"(?<![A-Za-z0-9])S(\d{1,3})E(\d{1,4})(?![A-Za-z0-9])", re.IGNORECASE)


def standard_episode(name: str) -> tuple[int, int] | None:
    match = _STANDARD.search(name)
    return (int(match[1]), int(match[2])) if match else None


def protected_episode(name: str, mr: Any) -> tuple[int, int] | None:
    if getattr(mr, '_aggregate', False) or _is_video_file(name):
        return standard_episode(name)
    return None


def _extract_episode(file_name: str, *, mr: Any = None) -> tuple[int | None, int | None]:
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
    # 用规则替换后提取集数
    renamed = mr.sub(resolved_pattern, resolved_replace, text)
    return rendered_episode(renamed)


def rendered_episode(renamed: str) -> tuple[int | None, int | None]:
    if match := _RE_SEASON_EPISODE.search(renamed):
        return int(match.group(1)), int(match.group(2))
    if match := _RE_EPISODE_ONLY.search(renamed):
        return None, int(match.group(1))
    return None, None


def _is_video_file(file_name: str) -> bool:
    """判断是否是视频或压缩包文件"""
    name = str(file_name or "").strip().lower()
    if not name:
        return False
    for ext in _MEDIA_EXTS:
        if name.endswith(ext):
            return True
    return False


@dataclass(slots=True)
class Selection:
    url: str
    fid: str
    files: list[Item] = field(default_factory=list)


def _name_key(name, ignore_ext):
    return os.path.splitext(name)[0] if ignore_ext else name


def _saved_index(known, mr, ignore_ext):
    names = {_name_key(n, ignore_ext): n for n in known}
    episodes = {}
    for name in known:
        numbered = standard_episode(name) or _extract_episode(name, mr=mr)
        if numbered[1] is not None:
            episodes[numbered] = name
    return names, episodes


def render_files(files, mr, *, known=(), ignore_ext=False, skips=None, saved_index=None, filters=None, tv_skips=None):
    """Annotate only eligible rows, keeping the winning source identity intact."""
    from app.extensions.runtime.magic_rename import TV_PATTERN
    from app.extensions.runtime.rename_engine import transfer_name

    aggregate = getattr(mr, '_aggregate', False)
    plan = getattr(mr, 'plan', None)
    pattern, replace = mr._resolved_pattern, mr._resolved_replace
    search = re.compile(pattern, re.IGNORECASE) if pattern else None

    saved_names, saved_episodes = saved_index or _saved_index(known, mr, ignore_ext)
    winners = {}
    for item in files:
        name = item['file_name']
        numbered = protected_episode(name, mr)
        if not numbered and search and not search.search(name):
            item['filtered_by_search'] = True
            continue
        if plan and plan.fatal_reason and not numbered:
            item['skip_reason'] = plan.fatal_reason
            continue
        target = transfer_name(mr, pattern, replace, name)
        if not target:
            if not plan and pattern == TV_PATTERN:
                item['skip_reason'] = '无法从文件名确定电视剧集号，请检查命名规则'
                if tv_skips is not None:
                    tv_skips.add(name)
                continue
            reason = mr.blocked_reason(name) if plan else None
            item['skip_reason'] = reason or ('无法对照 TMDB 集号' if plan else '重命名结果为空')
            if plan and skips is not None:
                skips.setdefault(item['skip_reason'], set()).add(name)
            continue
        episode = numbered or rendered_episode(target)
        item['_episode'] = episode
        saved = saved_names.get(_name_key(name, ignore_ext)) or saved_names.get(_name_key(target, ignore_ext))
        if saved or episode in saved_episodes:
            item['file_name_saved'] = saved or saved_episodes[episode]
            item['skip_reason'] = '目标目录已存在同名文件' if saved else '目标目录已存在同集文件'
            continue
        item['file_name_re'] = target
        if target == name:
            if search and not search.search(name):
                item['rename_note'] = '原名已有季集号，未匹配改名规则，保留原名'
            else:
                item['rename_note'] = '无需改名' if replace else '未设置替换表达式，保留原名'
        identity = episode if aggregate and episode[0] is not None else _name_key(target, ignore_ext)
        by_tier = filters is not None and len(filters.thresholds) > 1
        score = (filters.tier(item) if by_tier else item.get('size') or 0, timestamp(item.get('updated_at')))
        previous = winners.get(identity)
        if not previous or score >= previous[0]:
            winners[identity] = (score, item)
        if previous:
            loser = previous[1] if score >= previous[0] else item
            reason = '重命名冲突（优先高档，同档保留较新文件）' if by_tier else '重命名冲突（保留最大）'
            loser.update(skip_reason=reason, file_name_re=None, rename_note=None)


def _fewest_switches(episodes):
    """Among equally ranked files, minimize directory changes, then link changes."""
    paths = {}
    for choices in episodes:
        # Keeping only the best predecessor per link and overall avoids a Cartesian product.
        by_link = {}
        for src, (cost, _) in paths.items():
            if src[0] not in by_link or cost < paths[by_link[src[0]]][0]:
                by_link[src[0]] = src
        best = min(paths, key=lambda src: paths[src][0], default=None)
        following = {}
        for source, item in choices.items():
            def cost_of(prev):
                changes, links, age = paths[prev][0]
                return changes + (prev != source), links + (prev[0] != source[0]), age

            if paths:
                candidates = (source, by_link.get(source[0]), best)
                prev = min((key for key in candidates if key in paths), key=cost_of)
                changes, links, age = cost_of(prev)
                tail = paths[prev][1]
            else:
                changes, links, age, tail = 0, 0, 0, None
            cost = (changes, links, age - timestamp(item.get('updated_at')))
            following[source] = cost, (source, item, tail)
        paths = following
    if not paths:
        return []
    _, tail = min(paths.values(), key=lambda pair: pair[0])
    picked = []
    while tail:
        source, item, tail = tail
        picked.append((source, item))
    return reversed(picked)


class EpisodePlanner:
    def __init__(self, db, task_data, filters: ShareFilters, *, known, current, season=None,
                 accepts_season=None, skips=None, aired=(None, None), log=None):
        from app.extensions.runtime.rename_engine import build_rename_engine
        from app.services.drama_share_autoupdate import auto_update_enabled

        self.filters = filters
        self.current, self.season = current or 0, season
        self.accepts_season = accepts_season
        self.aired_season, self.aired_episode = aired
        self.log = log
        self.rejected = set()
        self.skips = skips
        self.current_url = str(task_data.get('shareurl') or '').strip()
        self.candidate_skips = {}
        self.engine = build_rename_engine(db, task_data=task_data)
        aggregate = getattr(self.engine, '_aggregate', False)
        rules = bool(self.engine._resolved_pattern and self.engine._resolved_replace)
        self.numbered_only = not aggregate and not rules and auto_update_enabled(task_data.get('extra') or {})
        self.consecutive = aggregate or rules or self.numbered_only
        self.ignore_ext = task_data.get('ignore_extension')
        self.saved_index = _saved_index(known, self.engine, self.ignore_ext)
        if current is None:
            # Use the live destination listing, not a snapshot taken before a partial run.
            saved = [key for key, name in self.saved_index[1].items() if _is_video_file(name) and key[1]]
            if saved:
                self.season, self.current = max(saved, key=lambda key: (key[0] or 0, key[1]))
        self.ranks = {}
        self.choices = {}
        self.direct = None
        self.tmdb_error = None
        self.has_numbered_media = False

    def _eligible(self, files):
        for item in files:
            if self.numbered_only:
                item['_episode'] = standard_episode(item['file_name_re']) or (None, None)
            season, ep = item['_episode']
            if ep is None or ep <= self.current or not _is_video_file(item['file_name']):
                continue
            if self.accepts_season and not self.accepts_season(season):
                continue
            if self.season and season and self.season != season:
                continue
            yield item

    def _reject_folder(self, url, group, files, author):
        if not self.aired_season or not self.aired_episode:
            return False
        highest = max((item['_episode'][1] for item in files if item['_episode'][0] == self.aired_season), default=0)
        if highest <= self.aired_episode + 3:
            return False
        key = (url, group.fid)
        if self.log is not None and key not in self.rejected:
            self.rejected.add(key)
            folder = ' '.join(group.name.split()) or '指定目录'
            name = ' '.join(author.split())
            source = f'分享者：{name} · ' if name else ''
            season = f'S{self.aired_season:02d}'
            notice = (f'{source}文件夹：{folder} · 最新已播：{season}E{self.aired_episode:02d} · '
                      f'资源最高：{season}E{highest:02d}')
            self.log.suspect_folders.append(notice)
            self.log.line(f'疑似假资源，已过滤整个文件夹：{notice}')
        return True

    def add(self, url: str, groups: list[FileGroup], *, preferred=False, author=''):
        engine = self.engine
        fatal = getattr(getattr(engine, 'plan', None), 'fatal_reason', None)
        if groups and fatal and not getattr(engine, '_aggregate', False):
            # Another share may contain usable season/episode numbers without a TMDB table.
            self.tmdb_error = fatal
            if not self.has_numbered_media:
                self.has_numbered_media = any(protected_episode(f['file_name'], engine)
                                              for group in groups for f in group.files)
        skips = self.skips
        if skips is not None and url != self.current_url:
            skips = self.candidate_skips.setdefault(url, {})
        if not self.consecutive and len(self.filters.thresholds) > 1:
            self.numbered_only = any(standard_episode(f['file_name']) and _is_video_file(f['file_name'])
                                     for group in groups for f in group.files)
            self.consecutive = self.numbered_only
        for group in groups:
            mr = engine.for_folder(f['file_name'] for f in group.files) if hasattr(engine, 'for_folder') else engine
            render_files(group.files, mr, ignore_ext=self.ignore_ext, skips=skips, saved_index=self.saved_index,
                         filters=self.filters, tv_skips=getattr(self.log, 'tv_skips', None))
            files = [item for item in group.files if item.get('file_name_re')]
            if not files:
                continue
            # A later outlier must disqualify the whole group before it can replace any winner.
            eligible = self._eligible(files)
            if self.aired_season and self.aired_episode:
                eligible = list(eligible)
                if self._reject_folder(url, group, eligible, author):
                    continue
            if not self.consecutive:
                # A manual link with no episode rules can also contain unnumbered extras.
                latest = max(timestamp(f.get('updated_at')) for f in files)
                if not self.direct or latest > self.direct[0]:
                    self.direct = latest, Selection(url, group.fid, files)
                continue
            for item in eligible:
                key = item['_episode']
                tier = self.filters.tier(item)
                rank = (tier, group.priority, preferred)
                if rank > self.ranks.get(key, ()):
                    self.ranks[key] = rank
                    self.choices[key] = {}
                if rank == self.ranks[key]:
                    source = (url, group.fid)
                    old = self.choices[key].get(source)
                    if not old or timestamp(item.get('updated_at')) > timestamp(old.get('updated_at')):
                        item['_tier'] = tier
                        self.choices[key][source] = item

    def covered(self, season, latest):
        if not latest or not season:
            return False
        if self.season and (self.season, self.current) >= (season, latest):
            return True
        if self.current >= latest or (self.season and self.season != season):
            return False
        top = len(self.filters.thresholds)
        return all(self.ranks.get((season, ep), (-1,))[0] == top for ep in range(self.current + 1, latest + 1))

    def finish(self, *, last=None, log=None) -> list[Selection]:
        if self.tmdb_error and not self.has_numbered_media:
            raise RuntimeError(self.tmdb_error)
        if not self.consecutive:
            return [self.direct[1]] if self.direct else []
        first = self.current + 1
        seasons = [sn for sn, ep in self.choices if ep == first]
        if not seasons:
            return []
        season = self.season if self.season in seasons else min(seasons, key=lambda n: n or 0)
        episodes = []
        ep = first
        while (last is None or ep <= last) and (season, ep) in self.choices:
            episodes.append(self.choices[season, ep])
            ep += 1
        batches = []
        previous = None
        for source, item in _fewest_switches(episodes):
            if source != previous or len(batches[-1].files) == 100:
                batches.append(Selection(*source))
                previous = source
            batches[-1].files.append(item)
        if self.skips is not None:
            for url in {b.url for b in batches}:
                for reason, names in self.candidate_skips.get(url, {}).items():
                    self.skips.setdefault(reason, set()).update(names)
        if log:
            log(f'逐集择优：E{first}–E{ep - 1}，共 {len(episodes)} 集，{len(batches)} 批')
            if any(sn == season and number > ep for sn, number in self.choices):
                log(f'E{ep} 没有合格资源，后续集数暂不转存')
        return batches
