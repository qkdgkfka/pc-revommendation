"""What products cost on the days their price was seen at a shop, one price a day.

The bundled history comes with the project and is only read. What this
installation sees is stored beside it rather than in the price database, where
every write makes the server compute its estimates again.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import gzip
import json
import logging
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple
import zlib

from ..products.product_pages import product_page_key
from .price_age import seen_at, timestamp

logger = logging.getLogger(__name__)
PricesByDay = Dict[str, int]  # The days are written as YYYY-MM-DD.

BUNDLED_NAME = 'price_history.json.gz'
RECORDED_NAME = 'price_history.db'
KOREA = timezone(timedelta(hours=9))  # The day at the shops, wherever the server runs.
LOCK_SECONDS = 2  # A visitor waits for this.

_LISTING_ID = re.compile(r'(danawa|compuzone)_[a-z]+_(\d+)')
_SCHEMA = """
    CREATE TABLE IF NOT EXISTS daily_prices (
        product TEXT NOT NULL, day TEXT NOT NULL, price INTEGER NOT NULL, seen_at REAL NOT NULL,
        PRIMARY KEY (product, day)) WITHOUT ROWID
"""
_STORE_PRICE = """
    INSERT INTO daily_prices VALUES (?,?,?,?)
    ON CONFLICT (product, day) DO UPDATE SET price=excluded.price, seen_at=excluded.seen_at
    WHERE excluded.seen_at >= daily_prices.seen_at
"""
_READ_PRICES = 'SELECT product, day, price FROM daily_prices'
_MAX_VARIABLES = 500  # Older versions of SQLite accept 999 in one statement.


def product_key(product: Mapping[str, Any]) -> str:
    """Identify a shop's product by its page, or else by the id that its listing got here; '' if neither does."""
    page = product_page_key(product.get('url'))
    listing = None if page else _LISTING_ID.fullmatch(str(product.get('id') or ''))
    return ':'.join(page or (listing.groups() if listing else ()))


def _daily_price(product: Mapping[str, Any]) -> Optional[Tuple[str, str, int, float]]:
    key, seen = product_key(product), timestamp(seen_at(product))
    if not key or seen is None:
        return None
    return key, datetime.fromtimestamp(seen, KOREA).date().isoformat(), int(product['price']), seen


def record_prices(folder: Path, products: Iterable[Mapping[str, Any]]) -> None:
    """Keep the last price seen of each product on each day. A failure loses only these prices."""
    rows = [row for row in map(_daily_price, products) if row]
    if not rows:
        return
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(folder / RECORDED_NAME, timeout=LOCK_SECONDS)) as conn, conn:
            conn.execute(_SCHEMA)
            conn.executemany(_STORE_PRICE, rows)
    except (OSError, sqlite3.Error):
        logger.warning('Could not record the prices seen at the shops', exc_info=True)


@lru_cache(maxsize=1)
def _read_bundle(path: Path, _modified_at: int) -> Dict[str, PricesByDay]:
    return json.loads(gzip.decompress(path.read_bytes()))['prices']


def bundled_prices(folder: Path) -> Dict[str, PricesByDay]:
    """Return the prices that come with the project. They are shared, so they must not be modified."""
    path = folder / BUNDLED_NAME
    try:
        return _read_bundle(path, path.stat().st_mtime_ns)
    except FileNotFoundError:
        return {}
    except (OSError, EOFError, zlib.error, ValueError, KeyError, TypeError):
        logger.warning('%s is damaged', path.name, exc_info=True)
        return {}


def recorded_prices(folder: Path, keys: Optional[Iterable[str]] = None) -> List[Tuple[str, str, int]]:
    """Return the (product, day, price) rows that this installation recorded, of all products or of some."""
    path = folder / RECORDED_NAME
    if not path.exists():
        return []
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=LOCK_SECONDS)) as conn:
            if keys is None:
                return conn.execute(_READ_PRICES).fetchall()
            wanted, rows = list(keys), []
            for start in range(0, len(wanted), _MAX_VARIABLES):
                some = wanted[start:start + _MAX_VARIABLES]
                rows += conn.execute(f"{_READ_PRICES} WHERE product IN ({','.join('?' * len(some))})", some)
            return rows
    except sqlite3.Error:
        logger.warning('Could not read the recorded prices', exc_info=True)
        return []


def price_history(folder: Path, keys: Iterable[str]) -> Dict[str, List[Tuple[str, int]]]:
    """Return the (day, price) pairs known of each product, the oldest first."""
    bundled = bundled_prices(folder)
    history = {key: dict(bundled.get(key, {})) for key in keys}
    for key, day, price in recorded_prices(folder, history):
        history[key][day] = price
    return {key: sorted(prices.items()) for key, prices in history.items()}
