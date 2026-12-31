"""Read numbers from listings, requests and files, where anything may be missing or wrong."""
from __future__ import annotations

import math
from typing import Any, Optional


def safe_float(value: Any, default: float = 0.0) -> float:
    """Return the value as a finite number, or the default."""
    try:
        number = float(value)
    except Exception:
        return default
    return number if math.isfinite(number) else default


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except Exception:
        return default


def positive_number(value: Any) -> Optional[float]:
    """Return a finite number above zero, or None for anything else, such as a yes or no."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def clamp(value: float, lowest: float = 0.0, highest: float = 1.0) -> float:
    return max(lowest, min(highest, value))
