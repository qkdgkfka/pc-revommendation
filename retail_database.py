"""Products of the collection script and the history of their prices, in the price database."""
from __future__ import annotations

from contextlib import closing
import json
import logging
from pathlib import Path
import sqlite3
from threading import RLock
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlsplit

from url_safety import PRODUCT_PAGE_HOSTS

logger = logging.getLogger(__name__)
Row = Dict[str, Any]
Products = Dict[str, List[Row]]  # By part type.

WRITE_LOCK_SECONDS = 20
# A visitor waits for this: after a short while the last products are the better answer.
READ_LOCK_SECONDS = 1
RETRY_SECONDS = 5

_SCHEMA = """
    CREATE TABLE IF NOT EXISTS retail_products (
        part_type TEXT NOT NULL, sku TEXT NOT NULL, name TEXT NOT NULL,
        price INTEGER NOT NULL, product_url TEXT NOT NULL, image_url TEXT NOT NULL,
        price_checked_at TEXT NOT NULL, image_checked_at TEXT NOT NULL,
        metadata TEXT NOT NULL, PRIMARY KEY(part_type,sku));
    CREATE TABLE IF NOT EXISTS retail_price_history (
        part_type TEXT NOT NULL, sku TEXT NOT NULL, price INTEGER NOT NULL,
        checked_at TEXT NOT NULL, product_url TEXT NOT NULL,
        PRIMARY KEY(part_type,sku,checked_at));
"""
_STORE_PRODUCT = """
    INSERT INTO retail_products VALUES (?,?,?,?,?,?,?,?,?)
    ON CONFLICT(part_type,sku) DO UPDATE SET name=excluded.name,
    price=excluded.price,product_url=excluded.product_url,image_url=excluded.image_url,
    price_checked_at=excluded.price_checked_at,image_checked_at=excluded.image_checked_at,
    metadata=excluded.metadata
    WHERE julianday(excluded.price_checked_at)>=julianday(retail_products.price_checked_at)
"""
_NO_PRODUCTS: Products = {}

_lock = RLock()
_known: Dict[Path, Tuple[Any, Products]] = {}
_retry_at: Dict[Path, float] = {}


def _complete(item: Row) -> bool:
    """Whether both the price and the photo of the product were verified."""
    try:
        return bool(all(item.get(field) for field in ('id', 'name', 'price_checked_at', 'image_checked_at', 'image_url'))
                    and 1000 <= float(item.get('price', 0)) <= 20_000_000
                    and urlsplit(item.get('url', '')).hostname in PRODUCT_PAGE_HOSTS)
    except (AttributeError, TypeError, ValueError):
        return False


def save_products(path: Any, kind: str, items: Iterable[Row]) -> int:
    """Store the verified products and add their prices to the history; return how many there were."""
    accepted = [item for item in items if _complete(item)]
    if not accepted:
        return 0
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock, closing(sqlite3.connect(path, timeout=WRITE_LOCK_SECONDS)) as conn, conn:
        conn.executescript(_SCHEMA)
        for item in accepted:
            price, checked_at = int(item['price']), item['price_checked_at']
            conn.execute(_STORE_PRODUCT, (
                kind, item['id'], item['name'], price, item['url'], item['image_url'],
                checked_at, item['image_checked_at'], json.dumps(item, ensure_ascii=False)))
            conn.execute('INSERT OR IGNORE INTO retail_price_history VALUES (?,?,?,?,?)',
                         (kind, item['id'], price, checked_at, item['url']))
    return len(accepted)


def _file_stamp(path: Path) -> Optional[Tuple[int, int, int]]:
    try:
        stat = path.stat()
        return stat.st_mtime_ns, stat.st_size, stat.st_ino
    except FileNotFoundError:
        return None


def read_products(path: Any) -> Products:
    """Return the collected products; the same object until the database changes."""
    path = Path(path).resolve()
    with _lock:
        # Committed writes may live only in the write-ahead log, and a replaced
        # file can keep its size and time: together they identify the content.
        stamp = _file_stamp(path), _file_stamp(Path(f'{path}-wal'))
        if stamp[0] is None:
            _known.pop(path, None)
            return _NO_PRODUCTS
        known = _known.get(path)
        if known and (known[0] == stamp or time.monotonic() < _retry_at.get(path, 0)):
            return known[1]
        try:
            products = _read_table(path)
        except sqlite3.Error:
            logger.warning('Could not read the collected products', exc_info=True)
            _retry_at[path] = time.monotonic() + RETRY_SECONDS
            _known[path] = known or (None, _NO_PRODUCTS)
            return _known[path][1]
        _known[path] = stamp, products
        return products


def _read_table(path: Path) -> Products:
    products: Products = {}
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=READ_LOCK_SECONDS)) as conn:
        conn.execute('BEGIN')
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='retail_products'").fetchone():
            return _NO_PRODUCTS
        for kind, metadata in conn.execute('SELECT part_type, metadata FROM retail_products'):
            try:
                products.setdefault(kind, []).append(json.loads(metadata))
            except ValueError:
                logger.warning('Skipped an unreadable product of kind %s', kind)
    return products
