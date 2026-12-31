"""SQLite: an in-memory snapshot of observed prices and benchmarks, and storing new prices."""
from __future__ import annotations

from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
import logging
from pathlib import Path
import re
import sqlite3
from threading import RLock
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlencode

from .. import runtime as state
from ..common.display import resolution_key
from ..common.files import file_stamp
from ..common.numbers import safe_float, safe_int
from ..products.graphics_names import vendor_normalize
from ..products.name_matching import compatible_price_name
from ..products.product_pages import normalize_product_url
from ..products.product_parsing import canonical_name, clean_visible_text, normalize_text
from ..shops import quote_rules
from ..shops.price_age import is_current

logger = logging.getLogger(__name__)
_db_lock = RLock()
_RETRY_SECONDS = 5
_COMPONENT_DETAILS = ('brand', 'model', 'socket', 'vram', 'tdp')
_PRICE_COLUMNS = {'component_id', 'price', 'currency', 'shop', 'url', 'scraped_at'}
_BENCHMARK_COLUMNS = {'component_id', 'game', 'resolution', 'setting', 'avg_fps', 'low1_fps', 'source_url', 'scraped_at'}


def table_columns(conn: sqlite3.Connection, table: str) -> set:
    try:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    except Exception:
        return set()


_SCHEMA = """
    CREATE TABLE IF NOT EXISTS components (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        type       TEXT NOT NULL,
        name       TEXT NOT NULL,
        brand      TEXT,
        model      TEXT,
        socket     TEXT,
        vram       INTEGER,
        tdp        INTEGER,
        perf_score INTEGER DEFAULT 0,
        msrp       INTEGER DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(type, name)
    );
    CREATE TABLE IF NOT EXISTS prices (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        component_id INTEGER NOT NULL REFERENCES components(id),
        shop         TEXT NOT NULL,
        currency     TEXT NOT NULL DEFAULT 'KRW',
        price        INTEGER NOT NULL,
        url          TEXT,
        scraped_at   TEXT DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(component_id, shop, scraped_at)
    );
    CREATE TABLE IF NOT EXISTS benchmarks (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        component_id INTEGER NOT NULL REFERENCES components(id),
        game         TEXT NOT NULL,
        resolution   TEXT NOT NULL,
        setting      TEXT NOT NULL,
        avg_fps      REAL,
        low1_fps     REAL,
        source_url   TEXT,
        scraped_at   TEXT DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(component_id, game, resolution, setting, source_url)
    );
"""
# Columns that a database created by an earlier version can lack.
_ADDED_COLUMNS = {
    "components": {
        "brand": "TEXT",
        "model": "TEXT",
        "socket": "TEXT",
        "vram": "INTEGER",
        "tdp": "INTEGER",
        "perf_score": "INTEGER DEFAULT 0",
        "msrp": "INTEGER DEFAULT 0",
        "created_at": "TEXT DEFAULT CURRENT_TIMESTAMP",
    },
    "prices": {
        "currency": "TEXT NOT NULL DEFAULT 'KRW'",
        "url": "TEXT",
        "scraped_at": "TEXT DEFAULT CURRENT_TIMESTAMP",
    },
}


def create_tables(path: Path) -> None:
    """Create the tables that are missing, and the columns that an older database lacks."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript(_SCHEMA)
        for table, columns in _ADDED_COLUMNS.items():
            existing = table_columns(conn, table)
            for column, definition in columns.items():
                if column not in existing:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _ensure_db_connection(create: bool = False) -> Optional[sqlite3.Connection]:
    if create:
        create_tables(state.DB_PATH)
    if not state.DB_PATH.exists():
        return None
    # Reading never needs write access, so a mistake elsewhere cannot change the data.
    conn = (sqlite3.connect(str(state.DB_PATH)) if create else
            sqlite3.connect(state.DB_PATH.resolve().as_uri() + '?mode=ro', uri=True))
    conn.row_factory = sqlite3.Row
    return conn


def upsert_component(conn: sqlite3.Connection, part_type: str, name: str) -> int:
    """Return the id under which a part is stored, after adding it if it is new."""
    kind = normalize_text(part_type).upper() or 'PART'
    clean_name = clean_visible_text(name)
    vendor = vendor_normalize(clean_name) if kind in {'CPU', 'GPU'} else ''
    conn.execute('INSERT OR IGNORE INTO components(type, name, brand) VALUES (?,?,?)', (kind, clean_name, vendor))
    # In databases of the collection script a name is unique, whatever the type of its part.
    return conn.execute('SELECT id FROM components WHERE name=? ORDER BY type=? DESC LIMIT 1',
                        (clean_name, kind)).fetchone()[0]


def database_stamp() -> Tuple[Any, ...]:
    """Identify what the database holds now. Committed writes may live only in the write-ahead log."""
    return file_stamp(state.DB_PATH), file_stamp(f'{state.DB_PATH}-wal')


def load_db_cache() -> None:
    """Read the database again, or keep the previous snapshot if that fails."""
    with _db_lock:
        revision = database_stamp()
        try:
            conn = _ensure_db_connection()
            if conn is None:
                snapshot = _snapshot([], [], [], loaded=False)
            else:
                with closing(conn):
                    snapshot = _read_snapshot(conn)
        except sqlite3.Error:
            # Busy or damaged: prices seen a moment ago are better than none.
            logger.warning('Could not read the price database', exc_info=True)
            state.DB_CACHE['_retry_at'] = time.monotonic() + _RETRY_SECONDS
            return
        state.BENCHMARK_LOOKUP_CACHE.clear()
        state.DB_CACHE.update(snapshot)
        # A concurrent replacement stays detectable on the next read.
        state.DB_CACHE['_file_revision'] = revision
        state.DB_CACHE['_generation'] = state.DB_CACHE.get('_generation', 0) + 1


def ensure_db_cache_loaded() -> None:
    def outdated() -> bool:
        return (state.DB_CACHE.get('_file_revision') != stamp
                and time.monotonic() >= state.DB_CACHE.get('_retry_at', 0))

    stamp = database_stamp()
    if outdated():
        with _db_lock:
            if outdated():
                load_db_cache()


def _read_snapshot(conn: sqlite3.Connection) -> Dict[str, Any]:
    # All tables belong to one SQLite read snapshot, including concurrent WAL writes.
    conn.execute('BEGIN')
    known = table_columns(conn, 'components')
    if not known:
        return _snapshot([], [], [])
    details = ', '.join(name if name in known else f'NULL AS {name}' for name in _COMPONENT_DETAILS)
    components = conn.execute(f'SELECT id, type, name, {details} FROM components')
    prices = conn.execute("""
        SELECT c.type, c.name, p.price, p.currency, p.shop, p.url, p.scraped_at
        FROM prices p
        JOIN components c ON c.id = p.component_id
        ORDER BY p.scraped_at DESC, p.id DESC
    """) if _PRICE_COLUMNS <= table_columns(conn, 'prices') else []
    benchmarks = conn.execute("""
        SELECT c.type, c.name, b.game, b.resolution, b.setting, b.avg_fps, b.low1_fps, b.source_url, b.scraped_at
        FROM benchmarks b
        JOIN components c ON c.id = b.component_id
        ORDER BY b.scraped_at DESC, b.id DESC
    """) if _BENCHMARK_COLUMNS <= table_columns(conn, 'benchmarks') else []
    return _snapshot(map(dict, components), map(dict, prices), map(dict, benchmarks))


def _snapshot(components: Iterable[Dict[str, Any]], prices: Iterable[Dict[str, Any]],
              benchmarks: Iterable[Dict[str, Any]], *, loaded: bool = True) -> Dict[str, Any]:
    """Index the rows, of which the newest come first."""
    components = list(components)
    by_name: Dict[str, Dict[str, Any]] = {}
    by_url: Dict[str, Dict[str, Any]] = {}
    for row in prices:
        name, url = canonical_name(row['name']), normalize_product_url(row['url'])
        if name:
            by_name.setdefault(name, row)
        if url:
            by_url.setdefault(url, row)

    measured: Dict[str, Dict[str, List[Dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    count = 0
    for row in benchmarks:
        name = canonical_name(row['name'])
        if not name:
            continue
        count += 1
        measured[name][normalize_text(row['game']).replace(' ', '_')].append({
            **row, 'avg_fps': safe_float(row['avg_fps']), 'low1_fps': safe_float(row['low1_fps']),
            'resolution': resolution_key(row['resolution']), 'setting': normalize_text(row['setting']),
        })
    return {
        'loaded': loaded,
        'components': components,
        'prices_by_name': by_name,
        'prices_by_url': by_url,
        'benchmarks_by_name': {name: dict(games) for name, games in measured.items()},
        'summary': {'components': len(components), 'prices': max(len(by_name), len(by_url)), 'benchmarks': count} if loaded else {},
    }


def _best_match_key(query: str, keys: Iterable[str], eligible=None) -> Optional[str]:
    """Pick the first best name, validating only candidates that can win."""
    q = canonical_name(query)
    if not q:
        return None
    keys_list = list(keys)
    if q in keys_list and (eligible is None or eligible(q)):
        return q

    q_tokens = set(q.split())
    best = None
    best_score = 0.0
    for key in keys_list:
        if key == q:
            continue  # An exact candidate was already rejected above.
        k_tokens = set(key.split())
        inter = len(q_tokens & k_tokens)
        denom = max(1, len(q_tokens | k_tokens))
        score = inter / denom
        if q in key or key in q:
            score += 0.6
        if score >= 0.25 and score > best_score and (eligible is None or eligible(key)):
            best = key
            best_score = score
    return best


def db_lookup_price_info(part: Dict[str, Any], part_type: str) -> Optional[Dict[str, Any]]:
    """Return the newest stored price of a part: by its exact product page, else by its name."""
    ensure_db_cache_loaded()
    kind = normalize_text(part_type)
    name = part.get('name')

    def usable(row: Optional[Dict[str, Any]]) -> bool:
        return bool(row and normalize_text(row.get('type')) in ('', kind)
                    and str(row.get('currency') or 'KRW').upper() == 'KRW'
                    and quote_rules.retail_quote_valid(kind, name, row))

    url = normalize_product_url(
        part.get('url') or part.get('shop_url') or part.get('product_url') or part.get('source_url'))
    row = (state.DB_CACHE.get('prices_by_url') or {}).get(url) if url else None
    if usable(row):
        return _price_info_from_row(row, part, matched_by='url_exact', price_source='db_url_exact')

    rows = state.DB_CACHE.get('prices_by_name') or {}
    key = canonical_name(name)
    # Exact catalog models are common; only scan the inventory for fuzzy matches.
    match = key if usable(rows.get(key)) else _best_match_key(
        key, rows, lambda candidate: candidate != key and usable(rows[candidate]))
    if not match or not compatible_price_name(name, rows[match].get('name')):
        return None
    return _price_info_from_row(rows[match], part, matched_by='name_match',
                                price_source='db_name_exact' if match == key else 'db_name_fuzzy')


def _price_info_from_row(row: Dict[str, Any], part: Dict[str, Any], *, matched_by: str, price_source: str) -> Dict[str, Any]:
    return {
        'price': safe_int(row['price']),
        'shop': row.get('shop') or 'Danawa',
        'url': row.get('url') or part.get('url') or quote_rules.danawa_search_url(part.get('name')),
        'currency': row.get('currency') or 'KRW',
        'scraped_at': row.get('scraped_at'),
        'stale': not is_current(row.get('scraped_at')),
        'matched_by': matched_by,
        'price_source': price_source,
        'name': row.get('name'),
        'type': row.get('type'),
    }


def db_lookup_price(part: Dict[str, Any], part_type: str) -> Optional[int]:
    info = db_lookup_price_info(part, part_type)
    return safe_int(info.get('price'), 0) if info and not info.get('stale') else None


def part_image_endpoint(part: Dict[str, Any], part_type: Any) -> str:
    name = clean_visible_text(part.get('product_name') or part.get('name'))
    return '/api/part-image?' + urlencode({'type': normalize_text(part_type), 'name': name}) if name else ''


def market_lookup_name(part: Dict[str, Any], part_type: Any) -> str:
    """Name a part for a price search; cards of one model differ in price by their memory."""
    name = clean_visible_text(part.get('product_name') or part.get('name'))
    memory = safe_int(part.get('vram'), 0)
    if normalize_text(part_type) == 'gpu' and memory and not re.search(r'\b\d+\s*gb\b', name, re.I):
        name += f' {memory}GB'
    return name


def store_danawa_price(part: Dict[str, Any], part_type: str, live: Dict[str, Any]) -> Dict[str, Any]:
    """Keep a price just seen at a shop, and return it as a price quote."""
    name = clean_visible_text(live.get('product_name') or live.get('name') or part.get('name'))
    shop = live.get('shop') or 'Danawa'
    price = safe_int(live.get('price'), 0)
    checked_at = (live.get('price_checked_at') or live.get('scraped_at')
                  or datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z'))
    conn = _ensure_db_connection(create=True)
    if conn is not None:
        with closing(conn), conn:
            conn.execute("""
                INSERT OR IGNORE INTO prices(component_id, shop, currency, price, url, scraped_at)
                VALUES (?,?,?,?,?,?)
            """, (upsert_component(conn, part_type, name), shop, 'KRW', price, live.get('url') or '', checked_at))
        load_db_cache()
    source = shop.lower() + '_top'
    return {
        'price': price,
        'shop': shop,
        'url': live.get('url') or quote_rules.danawa_search_url(name),
        'image_url': live.get('image_url') or part.get('image_url') or part_image_endpoint({'name': name}, part_type),
        'currency': 'KRW',
        'scraped_at': checked_at,
        'stale': False,
        'verified': True,
        'price_status': live.get('price_status') or 'verified',
        'matched_by': live.get('matched_by') or source,
        'price_source': live.get('price_source') or source + '_live',
        'name': name,
        'product_name': live.get('name') or name,
        'type': normalize_text(part_type).upper(),
    }
