"""When a price was seen at a shop, and how long it counts as the current one."""
from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any, Iterator, Mapping, Optional

MAX_PRICE_AGE_SECONDS = 24 * 60 * 60


def seen_at(row: Mapping[str, Any]) -> str:
    """Return the time, in ISO format, that a row states for its price."""
    return str(row.get('price_checked_at') or row.get('scraped_at') or row.get('checked_at') or '')


def timestamp(iso_time: Any) -> Optional[float]:
    """Read a time in ISO format; without a zone it is in UTC."""
    try:
        moment = datetime.fromisoformat(str(iso_time or '').strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()


def is_current(iso_time: Any, now: Optional[float] = None) -> bool:
    """Whether a price seen at this time may still be shown as the current one."""
    seen = timestamp(iso_time)
    return seen is not None and 0 <= (time.time() if now is None else now) - seen < MAX_PRICE_AGE_SECONDS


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
