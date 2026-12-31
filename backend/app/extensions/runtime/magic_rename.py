from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from natsort import natsorted


TV_PATTERN = r"^.*\.(mp4|mkv|avi|mov|wmv|flv|webm|m4v|ts|m2ts|mpg|mpeg|3gp|cas|zip)$"
_TV_NUMBER = r"(?:\d{1,4}|[零〇一二三四五六七八九十百两]{1,6})"
_TV_SEASON = re.compile(rf"(?<![a-z0-9])s(\d{{1,3}})(?![a-z0-9])|第\s*({_TV_NUMBER})\s*季", re.I)
_TV_EPISODE = re.compile(
    rf"(?<![a-z0-9])e(?:p(?:isode)?)?[ ._-]*(\d{{1,4}})(?![a-z0-9])|"
    rf"第\s*({_TV_NUMBER})\s*[集话話]|(?<!\d)(\d{{1,4}})\s*[集话話]", re.I,
)
_TV_NOISE = re.compile(
    r"(?<!\d)(?:19|20)\d{2}[-./年 ]\d{1,2}[-./月 ]\d{1,2}日?(?!\d)|"
    r"(?<!\d)\d{3,4}\s*[x×]\s*\d{3,4}(?!\d)|"
    r"[hx][ ._-]?26[456]|(?:ddp?|aac|dts|e?ac[ ._-]?3|truehd|atmos)[ ._-]*[1257]\.[01](?:\.[24])?|"
    r"(?<!\d)(?:[257]\.1(?:\.[24])?|(?:23|29|59|119)\.\d+\s*fps|"
    r"\d+\s*(?:fps|hz|bit|kbps|mbps|[kmgt]b|声道|帧|[kip]))(?![a-z0-9])",
    re.I,
)
_TV_STANDALONE = re.compile(r"(?:^|[\W_])(\d{1,3})(?=$|[\W_])")
_TV_RANGE = re.compile(r"(?:e(?:p)?\d{1,4}|第\s*\d{1,4}集?)\s*[-~至+]\s*(?:s\d{1,3})?(?:ep?|第)?\d{1,4}(?![a-z0-9])", re.I)


def _tv_number(raw: str) -> int | None:
    if raw.isdigit():
        return int(raw)
    from app.services.tmdb_rename import _cn_number

    return _cn_number(raw.replace("〇", "零"))


def _tv_numbers(file_name: str) -> tuple[int, int] | None:
    from app.services.drama_share_consecutive import standard_episode

    stem = os.path.splitext(file_name)[0]
    if _TV_RANGE.search(stem):
        return None
    if pair := standard_episode(stem):
        return pair if pair[1] else None
    seasons = {_tv_number(m[1] or m[2]) for m in _TV_SEASON.finditer(stem)}
    if len(seasons) > 1 or None in seasons:
        return None
    season = seasons.pop() if seasons else 1
    episodes = {_tv_number(m[1] or m[2] or m[3]) for m in _TV_EPISODE.finditer(stem)}
    if not episodes:
        # Only use an isolated number after removing season and release metadata.
        clean = _TV_NOISE.sub(" ", _TV_SEASON.sub(" ", stem))
        episodes = {int(m[1]) for m in _TV_STANDALONE.finditer(clean)}
    if len(episodes) != 1:
        return None
    episode = episodes.pop()
    return (season, episode) if episode else None


_SHOW_PLUS_PATTERN = (
    r"^(?!.*(?:[（(【\[]\s*[上中下一二三]\s*[）)】\]]|[①②③]|(?<![a-z0-9])p(?:art)?[\s_.-]*[123](?![a-z0-9])))"
    r".*?(?:第\s*|(?<![\d零一二三四五六七八九十百两])(?=\d{1,3}\s*[期周週]))"
    r"(\d{1,4}|[零一二三四五六七八九十百两]{1,5})\s*[期周週]"
    # A title such as 上班第一天 is not a part label.
    r"(?![\s:：·、_.。\-—]*[上中下](?:半部分|部分|半场|半段|段|篇|集)?(?![\u3400-\u9fff]))"
    r".*\.(mp4|mkv|avi|mov|wmv|flv|webm|m4v|ts|m2ts|mpg|mpeg|3gp|cas|zip)$"
)


class MagicRename:
    magic_regex: dict[str, dict[str, str]] = {
        "$TV_MAGIC": {
            "pattern": TV_PATTERN,
            "replace": r"{TASKNAME}-{SXX}E{E0}.{EXT}",
        },
        "$SHOW_PLUS": {
            "pattern": _SHOW_PLUS_PATTERN,
            "replace": r"{TASKNAME}-{SXX}E{E0}.{EXT}",
        },
        "$SHOW_PRO": {
            # 允许“第N期”与上下集标记之间带有标题，例如：第7期：云绮织梦Ⅰ（上）
            "pattern": r"^(?!.*纯享)(?!.*加更).*?第(\d+)期(?:(?:.*?[（(][上下][）)])|(?:[\s(（]?[上下])).*?\.(mp4|mkv|zip)$",
            "replace": r"{TASKNAME}-{SXX}E{E2}.{EXT}",
        },
        "$SHOW_SOLO": {
            # 允许“第N期”与上中下集标记之间带有标题，例如：第7期：云绮织梦Ⅰ（上）
            "pattern": r"^(?!.*纯享)(?!.*加更).*?第(\d+)期(?:(?:.*?[（(][上中下][）)])|(?:[\s(（]?[上中下])).*?\.(mp4|mkv|zip)$",
            "replace": r"{TASKNAME}-{SXX}E{E3}.{EXT}",
        },
    }

    magic_variable: dict[str, Any] = {
        "{TASKNAME}": "",
        "{EXT}": [r"(?<=\.)\w+$"],
        "{CHINESE}": [r"[\u4e00-\u9fa5]{2,}"],
        "{DATE}": [
            r"(18|19|20)?\d{2}[\.\-/年]\d{1,2}[\.\-/月]\d{1,2}",
            r"(?<!\d)[12]\d{3}[01]?\d[0123]?\d",
            r"(?<!\d)[01]?\d[\.\-/月][0123]?\d",
        ],
        "{YEAR}": [r"(?<!\d)(18|19|20)\d{2}(?!\d)"],
        "{S}": [r"(?<=[Ss])\d{1,2}(?=[EeXx])", r"(?<=[Ss])\d{1,2}"],
        "{SXX}": [r"[Ss]\d{1,2}(?=[EeXx])", r"[Ss]\d{1,2}"],
        "{E}": [
            r"(?<=[Ss]\d\d[Ee])\d{1,3}",
            r"(?<=[Ee])\d{1,3}",
            r"(?<=[Ee][Pp])\d{1,3}",
            r"(?<=第)\d{1,3}(?=[集期话部篇])",
            r"(?<!\d)\d{1,3}(?=[集期话部篇])",
            r"(?!.*19)(?!.*20)(?<=[\._])\d{1,3}(?=[\._])",
            r"^\d{1,3}(?=\.\w+)",
            r"(?<!\d)\d{1,3}(?!\d)(?!$)",
        ],
        "{PART}": [r"(?<=[集期话部篇第])[上中下一二三四五六七八九十]", r"[上中下一二三四五六七八九十]"],
        "{VER}": [r"[\u4e00-\u9fa5]+版"],
        "{I}": "",
        "{E0}": [
            r"(?<=[Ss]\d\d[Ee])\d{1,3}",
            r"(?<=[Ee])\d{1,3}",
            r"(?<=[Ee][Pp])\d{1,3}",
            r"(?<=第)\d{1,3}(?=[集期话部篇])",
            r"(?<!\d)\d{1,3}(?=[集期话部篇])",
            r"(?!.*19)(?!.*20)(?<=[\._])\d{1,3}(?=[\._])",
            r"^\d{1,3}(?=\.\w+)",
            r"(?<!\d)\d{1,3}(?!\d)(?!$)",
        ],
        "{E2}": [
            r"(?<=第)\d{1,3}(?=期[\s(（]?[上下])",
            r"(?<=第)\d{1,3}(?=[期])",
            r"(?<=[Ee])\d{1,3}",
        ],
        "{E3}": [
            r"(?<=第)\d{1,3}(?=期[\s(（]?[上中下])",
            r"(?<=第)\d{1,3}(?=[期])",
            r"(?<=[Ee])\d{1,3}",
        ],
    }

    priority_list = [
        "更新",
        "超前点映",
        "抢先看",
        "加更",
        "精编版",
        "纯享",
        "未播",
        "彩蛋",
        "花絮",
        "番外",
        "幕后",
        "特辑",
        "预告",
        "合集",
        "特别篇",
        "先导片",
        "大结局",
        "结局",
        "完结",
        "上",
        "中",
        "下",
        "一",
        "二",
        "三",
        "四",
        "五",
        "六",
        "七",
        "八",
        "九",
        "十",
        "百",
        "千",
        "万",
    ]

    def __init__(self, magic_regex: dict[str, dict[str, str]] | None = None, magic_variable: dict[str, Any] | None = None):
        if magic_regex:
            self.magic_regex = dict(self.magic_regex)
            self.magic_regex.update(magic_regex)
        if magic_variable:
            self.magic_variable = dict(self.magic_variable)
            self.magic_variable.update(magic_variable)
        self.dir_filename_dict: dict[int, str] = {}
        self._compiled_cache: dict[str, re.Pattern[str]] = {}
        self._last_prep_key: tuple[str | None, str] | None = None
        self._last_compiled_pattern: re.Pattern[str] | None = None
        self._last_prep: list[tuple[str, str, list[re.Pattern[str]] | None]] | None = None

    def set_taskname(self, taskname: str) -> None:
        self.magic_variable["{TASKNAME}"] = taskname

    def magic_regex_conv(self, pattern: str, replace: str) -> tuple[str, str]:
        if pattern in self.magic_regex:
            actual = self.magic_regex[pattern]["pattern"]
            if replace == "":
                replace = self.magic_regex[pattern]["replace"]
            return actual, replace
        return pattern, replace

    def _get_compiled(self, pattern: str) -> re.Pattern[str]:
        cached = self._compiled_cache.get(pattern)
        if cached is not None:
            return cached
        compiled = re.compile(pattern, re.IGNORECASE)
        self._compiled_cache[pattern] = compiled
        return compiled

    def _prepare_sub(self, replace: str) -> list[tuple[str, str, list[re.Pattern[str]] | None]]:
        relevant: list[tuple[str, str, list[re.Pattern[str]] | None]] = []
        for key, p_list in self.magic_variable.items():
            if key not in replace:
                continue
            if key == "{I}":
                continue
            if key == "{TASKNAME}":
                relevant.append(("taskname", key, None))
                continue
            if p_list and isinstance(p_list, list):
                relevant.append(("regex", key, [self._get_compiled(p) for p in p_list]))
                continue
            relevant.append(("clear", key, None))
        return relevant

    def _sub_single(
        self,
        compiled_pattern: re.Pattern[str] | None,
        replace_template: str,
        prep: list[tuple[str, str, list[re.Pattern[str]] | None]],
        file_name: str,
    ) -> str:
        replace = replace_template
        if compiled_pattern is not None and compiled_pattern.pattern == TV_PATTERN:
            if not compiled_pattern.match(file_name):
                return file_name
            numbers = _tv_numbers(file_name)
            if not numbers:
                return ""
            season, episode = numbers
            replace = replace.replace("{SXX}", f"S{season:02d}").replace("{S}", str(season))
            replace = replace.replace("{E0}", f"{episode:02d}").replace("{E}", str(episode))
        # Use the captured issue rather than an unrelated number in the title or date.
        if compiled_pattern is not None and compiled_pattern.pattern == _SHOW_PLUS_PATTERN:
            match = compiled_pattern.match(file_name)
            if not match:
                return file_name
            raw = match[1]
            if raw.isdigit():
                issue = int(raw)
            else:
                from app.services.tmdb_rename import _cn_number

                issue = _cn_number(raw)
            if not issue:
                return ""
            replace = replace.replace("{E0}", f"{issue:02d}").replace("{E}", str(issue))
        for key_type, key, compiled_list in prep:
            if key_type == "taskname":
                replace = replace.replace(key, str(self.magic_variable.get("{TASKNAME}", "")))
                continue
            if key_type == "regex":
                matched = False
                for cp in compiled_list or []:
                    m = cp.search(file_name)
                    if not m:
                        continue
                    value = m.group()
                    if key == "{DATE}":
                        digits = "".join([c for c in value if c.isdigit()])
                        value = str(datetime.now().year)[: (8 - len(digits))] + digits
                    elif key == "{E0}":
                        value = str(int(value)).zfill(2)
                    elif key == "{E2}":
                        ep = int(value)
                        if re.search(r"第\d+期(?:(?:.*?[（(]\s*[上下])|(?:[\s:：_\-]+[上下])|[上下])", file_name):
                            if re.search(r"第\d+期(?:(?:.*?[（(]\s*下)|(?:[\s:：_\-]+下)|下)", file_name):
                                value = str(ep * 2).zfill(2)
                            else:
                                value = str(ep * 2 - 1).zfill(2)
                        else:
                            value = str(ep).zfill(2)
                    elif key == "{E3}":
                        ep = int(value)
                        if re.search(r"第\d+期(?:(?:.*?[（(]\s*[上中下])|(?:[\s:：_\-]+[上中下])|[上中下])", file_name):
                            if re.search(r"第\d+期(?:(?:.*?[（(]\s*下)|(?:[\s:：_\-]+下)|下)", file_name):
                                value = str(ep * 3).zfill(2)
                            elif re.search(r"第\d+期(?:(?:.*?[（(]\s*中)|(?:[\s:：_\-]+中)|中)", file_name):
                                value = str(ep * 3 - 1).zfill(2)
                            else:
                                value = str(ep * 3 - 2).zfill(2)
                    replace = replace.replace(key, value)
                    matched = True
                    break
                if not matched:
                    replace = replace.replace(key, "S01" if key == "{SXX}" else "")
                continue
            replace = replace.replace(key, "")

        if compiled_pattern is not None:
            return compiled_pattern.sub(replace, file_name)
        return replace

    def sub(self, pattern: str, replace: str, file_name: str) -> str:
        if not pattern and replace == "":
            return file_name
        cache_key = (pattern or None, replace)
        if cache_key != self._last_prep_key:
            self._last_compiled_pattern = self._get_compiled(pattern) if pattern else None
            self._last_prep = self._prepare_sub(replace)
            self._last_prep_key = cache_key
        return self._sub_single(self._last_compiled_pattern, replace, self._last_prep or [], file_name)

    def _custom_sort_key(self, name: str) -> str:
        value = name
        for i, keyword in enumerate(self.priority_list):
            if keyword in value:
                value = value.replace(keyword, f"_{i:02d}_")
        return value

    def set_dir_file_list(self, file_list: list[dict[str, Any]], replace: str, start_index: int = 1) -> None:
        self.dir_filename_dict = {}
        filename_list = [f["file_name"] for f in file_list if not f.get("dir")]
        filename_list.sort()
        if not filename_list:
            return

        compiled_i_pattern = self._get_compiled(r"\{I+\}")
        match = compiled_i_pattern.search(replace)
        if not match:
            return
        magic_i = match.group()
        pattern_i = r"\d" * magic_i.count("I")

        pattern = replace.replace(magic_i, "🔢")
        for key in list(self.magic_variable.keys()):
            if key in pattern:
                pattern = pattern.replace(key, "🔣")
        compiled_backref = self._get_compiled(r"\\[0-9]+")
        pattern = compiled_backref.sub("🔣", pattern)
        pattern = f"({re.escape(pattern).replace('🔣', '.*?').replace('🔢', f')({pattern_i})(')})"
        compiled_dir_pattern = re.compile(pattern, re.IGNORECASE)

        last_match = compiled_dir_pattern.match(filename_list[-1])
        if last_match:
            self.magic_variable["{I}"] = int(last_match.group(2))

        for filename in filename_list:
            m = compiled_dir_pattern.match(filename)
            if not m:
                continue
            self.dir_filename_dict[int(m.group(2))] = m.group(1) + magic_i + m.group(3)

        if not self.dir_filename_dict:
            self.magic_variable["{I}"] = start_index - 1

    def sort_file_list(self, file_list: list[dict[str, Any]], dir_filename_dict: dict[int, str] | None = None, start_index: int = 1) -> None:
        filename_list = [f"{f['file_name_re']}_{f['updated_at']}" for f in file_list if f.get("file_name_re") and not f.get("dir")]
        dir_filename_dict = dir_filename_dict or self.dir_filename_dict
        filename_list = list(set(filename_list) | set(dir_filename_dict.values()))
        filename_list = natsorted(filename_list, key=self._custom_sort_key)

        name_to_sorted_idx = {name: idx for idx, name in enumerate(filename_list)}
        dir_values_set = set(dir_filename_dict.values())

        filename_index: dict[str, int] = {}
        for name in filename_list:
            if name in dir_values_set:
                continue
            i = name_to_sorted_idx[name] + start_index
            while i in dir_filename_dict:
                i += 1
            dir_filename_dict[i] = name
            filename_index[name] = i

        compiled_i_pattern = self._get_compiled(r"\{I+\}")
        for file in file_list:
            if not file.get("file_name_re"):
                continue
            m = compiled_i_pattern.search(file["file_name_re"])
            if not m:
                continue
            key = f"{file['file_name_re']}_{file.get('updated_at')}"
            i = filename_index.get(key, 0)
            if not i:
                continue
            file["file_name_re"] = compiled_i_pattern.sub(str(i).zfill(m.group().count("I")), file["file_name_re"])

    def is_exists(self, filename: str, filename_list: list[str], ignore_ext: bool = False) -> str | None:
        if ignore_ext:
            filename = os.path.splitext(filename)[0]
            filename_list = [os.path.splitext(f)[0] for f in filename_list]

        compiled_i_pattern = self._get_compiled(r"\{I+\}")
        m = compiled_i_pattern.search(filename)
        if m:
            magic_i = m.group()
            pattern_i = r"\d" * magic_i.count("I")
            pattern = re.escape(filename).replace(re.escape(magic_i), pattern_i)
            compiled_exist = re.compile(pattern, re.IGNORECASE)
            for fn in filename_list:
                if compiled_exist.match(fn):
                    return fn
            return None
        return filename if filename in filename_list else None
