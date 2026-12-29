"""Identify the files that an answer was computed from, and how long its prices keep their status."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import time
from typing import Any, Iterator, Tuple

from price_age import MAX_PRICE_AGE_SECONDS, seen_at, timestamp

from . import runtime as state


def file_stamp(path: Any) -> Tuple[Any, ...]:
    """Return a value that differs once the file is written or replaced."""
    try:
        stat = Path(path).stat()
    except OSError:
        return str(path), None
    return str(path), stat.st_mtime_ns, stat.st_size, stat.st_ino


def database_stamp() -> Tuple[Any, ...]:
    # Committed writes may live only in the write-ahead log.
    return file_stamp(state.DB_PATH), file_stamp(f'{state.DB_PATH}-wal')


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str,
                                     separators=(',', ':')).encode()).hexdigest()


def _price_times(value: Any) -> Iterator[float]:
    """Yield when each price within a nested answer was seen."""
    pending, visited = [value], set()
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            if id(item) in visited:
                continue
            visited.add(id(item))
            seen = timestamp(seen_at(item))
            if seen is not None:
                yield seen
            pending.extend(item.values())
        elif isinstance(item, (list, tuple)):
            pending.extend(item)


def freshness_ttl(value: Any, maximum: float = 300) -> float:
    """Return for how many seconds no price within the answer changes its status."""
    now = time.time()
    # A time in the future does not count as current until it is reached.
    changes = (seen if seen > now else seen + MAX_PRICE_AGE_SECONDS for seen in _price_times(value))
    first = min((moment for moment in changes if moment > now), default=now + maximum)
    return max(0, min(first, now + maximum) - now - .001)
