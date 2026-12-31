"""The display that a build is for: its resolution and refresh rate, however a request or a review names them."""
from __future__ import annotations

from typing import Any

from .numbers import safe_int

_RESOLUTION_NAMES = {
    '2160': '2160', '4k': '2160', 'uhd': '2160', '3840x2160': '2160', 'ultra hd': '2160',
    '1440': '1440', 'qhd': '1440', 'wqhd': '1440', '2560x1440': '1440',
}


def resolution_key(value: Any) -> str:
    """Return the number of lines: '1080', '1440' or '2160'. Anything unknown counts as the lowest."""
    return _RESOLUTION_NAMES.get(' '.join(str(value or '').lower().split()), '1080')


def refresh_value(value: Any) -> int:
    return max(30, safe_int(value, 60))
