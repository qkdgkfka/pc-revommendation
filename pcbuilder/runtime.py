"""Locations and memory caches that the services share."""
from __future__ import annotations

from threading import RLock
from typing import Any, Dict, Tuple, TYPE_CHECKING

from .common.cache import BoundedDict, MemoryCache
from .common.url_safety import LOOPBACK_NAMES
from .paths import DATA_DIR, ROOT

if TYPE_CHECKING:
    from .shops.market_search import ProductPager

DB_PATH = DATA_DIR / 'pc.db'
STATIC_DIR = ROOT / 'dist'
TRUSTED_HOSTS = LOOPBACK_NAMES

# The newest price database, by component name and product page.
DB_CACHE: Dict[str, Any] = {
    'loaded': False,
    'components': [],
    'prices_by_name': {},
    'prices_by_url': {},
    'benchmarks_by_name': {},
    'summary': {},
}
BENCHMARK_LOOKUP_CACHE: Dict[Tuple[Any, ...], Tuple[Dict[str, Any], ...]] = BoundedDict(4096)

# Pages of the retailers, and searches with the cursor that continues them.
MARKET_BROWSE_CACHE: Dict[Tuple[Any, ...], Dict[str, Any]] = BoundedDict(240)
MARKET_SEARCH_CACHE: Dict[Tuple[Any, ...], Tuple[ProductPager, str]] = {}
MARKET_SEARCH_LOCK = RLock()

IMAGE_URL_CACHE: Dict[Tuple[Any, ...], str] = BoundedDict(2048)
PREVIEW_CACHE = MemoryCache(max_entries=128, max_bytes=512 * 1024)
RECOMMENDATION_CACHE: Dict[Tuple[Any, ...], Tuple[float, Dict[str, Any], float]] = BoundedDict(32)
