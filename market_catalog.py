"""Products that were seen at the retailers, each with the date of its price.

They come from the bundled snapshot, from the live searches of this
installation and from the collection script. A saved price is never presented
as a live quote.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import wraps
from itertools import count
import json
import logging
from pathlib import Path
from threading import RLock
from typing import Any, Callable, Dict, Iterable, List, NamedTuple, Optional, Tuple
from urllib.parse import urlsplit

from atomic_files import write_atomically
from price_age import is_current, seen_at
from price_history import record_prices
from product_specs import with_stated_facts
from retail_database import read_products
from url_safety import PRODUCT_PAGE_HOSTS

logger = logging.getLogger(__name__)
Row = Dict[str, Any]
Products = Dict[str, List[Row]]  # By part type.

DATA_DIR = Path(__file__).resolve().parent / 'data'
SNAPSHOT_PATH = DATA_DIR / 'product_catalog.json'
CACHE_PATH = DATA_DIR / 'market_cache.json'
PART_TYPES = ('cpu', 'gpu', 'mb', 'ram', 'storage', 'hdd', 'psu', 'case', 'software')
MAX_REMEMBERED = 1200  # Products of each part type in the runtime cache.


class SavedProducts(NamedTuple):
    """The products of one part type. They are shared, so they must not be modified."""
    rows: Tuple[Row, ...]
    version: int  # Different whenever the products are.


_NO_PRODUCTS: Products = {}
_NO_ROWS: List[Row] = []


class _ProductFile(NamedTuple):
    """What was last read from a file. A damaged one keeps the products that it held before."""
    stamp: Any = None
    products: Products = _NO_PRODUCTS
    damaged: bool = False


_lock = RLock()
_files: Dict[Path, _ProductFile] = {}
_saved: Dict[str, Tuple[Tuple[Any, ...], SavedProducts]] = {}
_versions = count(1)


def _file_stamp(path: Path) -> Any:
    stat = path.stat()
    return stat.st_mtime_ns, stat.st_size, stat.st_ino


def _products_in(content: bytes) -> Products:
    payload = json.loads(content)
    products = payload.get('products', {}) if isinstance(payload, dict) else None
    if not isinstance(products, dict) or not all(isinstance(rows, list) for rows in products.values()):
        raise ValueError('The file does not list products by part type')
    return products


def _load_file(path: Path) -> _ProductFile:
    """Read a file if it changed since the last time. Raises OSError if it cannot be read now."""
    known = _files.get(path) or _ProductFile()
    try:
        stamp = _file_stamp(path)
    except FileNotFoundError:
        known = _ProductFile()
    else:
        if stamp != known.stamp:
            content = path.read_bytes()
            try:
                known = _ProductFile(stamp, _products_in(content))
            except ValueError:
                logger.warning('%s is damaged', path.name, exc_info=True)
                known = _ProductFile(stamp, known.products, damaged=True)
    _files[path] = known
    return known


def _read_file(path: Path) -> Products:
    try:
        return _load_file(path).products
    except OSError:
        logger.warning('Could not read %s', path.name, exc_info=True)
        return _files.get(path, _ProductFile()).products


def _verified_retail_row(item: Any) -> bool:
    if not isinstance(item, dict) or not isinstance(item.get('id'), str) or not item['id'] or not item.get('name'):
        return False
    try:
        address = urlsplit(item.get('url', ''))
        price = float(item.get('price', 0))
        return bool(seen_at(item) and 1000 <= price <= 20_000_000
                    and address.scheme in ('http', 'https') and address.hostname in PRODUCT_PAGE_HOSTS)
    except (AttributeError, TypeError, ValueError):
        return False


def _newest_rows(sources: Iterable[Iterable[Row]], part_type: str) -> List[Row]:
    """Merge the sources, keeping the latest price of each product."""
    newest: Dict[Any, Row] = {}
    for item in (item for source in sources for item in source if _verified_retail_row(item)):
        known = newest.get(item['id'], {})
        if seen_at(item) >= seen_at(known):
            newest[item['id']] = dict(item)
        elif item.get('image_url') == known.get('image_url') and item.get('image_checked_at'):
            known['image_checked_at'] = item['image_checked_at']
    for row in newest.values():
        row.update(
            part_type=part_type,
            price_checked_at=seen_at(row),
            price_source=('compuzone' if 'compuzone' in row['url'].lower() else 'danawa') + '_snapshot',
            source_url=row.get('source_url') or row['url'],
        )
    return [with_stated_facts(row, part_type) for row in newest.values()]


def _read_sources() -> Tuple[Products, ...]:
    return _read_file(SNAPSHOT_PATH), _read_file(CACHE_PATH), read_products(DATA_DIR / 'pc.db')


def _inventory(part_type: str, all_sources: Tuple[Products, ...]) -> SavedProducts:
    sources = tuple(source.get(part_type, _NO_ROWS) for source in all_sources)
    known = _saved.get(part_type)
    if known and all(before is now for before, now in zip(known[0], sources)):
        return known[1]
    saved = SavedProducts(tuple(_newest_rows(sources, part_type)), next(_versions))
    _saved[part_type] = sources, saved
    return saved


def saved_inventory(part_type: str) -> SavedProducts:
    """Return the saved products; the same object until one of their sources changes."""
    if part_type not in PART_TYPES:
        return SavedProducts((), 0)
    with _lock:
        return _inventory(part_type, _read_sources())


def saved_versions() -> Tuple[int, ...]:
    """Identify the saved products of all part types."""
    with _lock:
        sources = _read_sources()
        return tuple(_inventory(part_type, sources).version for part_type in PART_TYPES)


def from_saved_products(compute: Callable[[str, Tuple[Row, ...]], Any]) -> Callable[[str], Any]:
    """Turn a function of (part type, saved products) into one of the part type alone.

    It is computed again only when the products change, and once for all
    requests that wait for it at that moment. The result is shared, so it must
    not be modified.
    """
    locks = {part_type: RLock() for part_type in PART_TYPES}
    known: Dict[str, Tuple[int, Any]] = {}

    @wraps(compute)
    def current(part_type: str) -> Any:
        if part_type not in locks:
            return compute(part_type, ())
        saved = saved_inventory(part_type)
        with locks[part_type]:
            if known.get(part_type, (None,))[0] != saved.version:
                known[part_type] = saved.version, compute(part_type, saved.rows)
            return known[part_type][1]

    return current


def with_price_status(rows: Iterable[Row], now: Optional[datetime] = None) -> List[Row]:
    """Return copies of saved products with the status that their price has now."""
    moment = (now or datetime.now(timezone.utc)).timestamp()
    products = []
    for row in rows:
        current = is_current(seen_at(row), moment)
        products.append({**row, 'price_status': 'cached' if current else 'stale',
                         'price_verified': current, 'price_stale': not current, 'stale': not current})
    return products


def saved_products(part_type: str, now: Optional[datetime] = None) -> List[Row]:
    """Return copies of the saved products of one part type."""
    return with_price_status(saved_inventory(part_type).rows, now)


def remember_products(part_type: str, items: Iterable[Row]) -> None:
    """Keep products just seen at a shop. A failure to store them never loses earlier ones."""
    accepted = [dict(item) for item in items if _verified_retail_row(item)]
    if part_type not in PART_TYPES or not accepted:
        return
    record_prices(DATA_DIR, accepted)
    with _lock:
        try:
            known = _load_file(CACHE_PATH)
            if known.damaged:
                # It may still hold something that a person can recover.
                CACHE_PATH.replace(CACHE_PATH.with_name(CACHE_PATH.name + '.damaged'))
            remembered = {row['id']: row for row in (*known.products.get(part_type, _NO_ROWS), *accepted)}
            products = {**known.products, part_type: list(remembered.values())[-MAX_REMEMBERED:]}
            write_atomically(CACHE_PATH, json.dumps({
                'schema_version': 1,
                'updated_at': datetime.now(timezone.utc).isoformat(),
                'products': products,
            }, ensure_ascii=False, separators=(',', ':')))
            # What was just written need not be read back, and the products of
            # the other part types stay the same objects.
            _files[CACHE_PATH] = _ProductFile(_file_stamp(CACHE_PATH), products)
        except OSError:
            # Read-only, or in use by another program: the next search saves again.
            logger.info('Could not store the products seen at the shops', exc_info=True)
