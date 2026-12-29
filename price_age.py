"""When a price was seen at a shop, and whether it still counts as the current one."""
from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any, Mapping, Optional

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
