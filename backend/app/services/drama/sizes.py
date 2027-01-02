"""Minimum file sizes shared by drama tasks, share filters and templates."""
from __future__ import annotations

import re
from decimal import Decimal

from app.core.errors import bad_request

_UNITS = {'': 1, 'K': 1024, 'M': 1024**2, 'G': 1024**3, 'T': 1024**4}


def size_levels(value) -> dict[int, str]:
    text = str(value or '').strip()
    if not text:
        return {}
    if len(text) > 256:
        raise bad_request('MIN_SIZE_INVALID', '最小文件大小最多 256 个字符')
    thresholds = {}
    for part in re.split('[,，]', text):
        token = part.strip()
        match = re.fullmatch(r'([0-9]+(?:\.[0-9]*)?|\.[0-9]+)\s*([KMGT]?)B?', token.upper())
        if not match:
            raise bad_request('MIN_SIZE_INVALID', '最小文件大小格式错误，请用逗号分隔，如 3g, 1.5g, 800m')
        size = int(Decimal(match[1]) * _UNITS[match[2]])
        thresholds.setdefault(size, token)
    return dict(sorted(thresholds.items()))


def size_steps(value) -> list[str]:
    return list(reversed(size_levels(value).values()))
