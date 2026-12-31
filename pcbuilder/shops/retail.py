"""Read the result pages of the retailers, and fall back to products seen earlier."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import re
from socket import timeout as SocketTimeout
from threading import RLock
import time
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple
from urllib.parse import urlencode

from .. import runtime as state
from ..common.cache import SingleFlight
from ..common.downloads import download
from ..common.url_safety import retailer_url
from ..products.graphics_names import (
    gpu_maker_normalize,
    gpu_search_metadata,
    gpu_series_key,
    normalize_gpu_maker_prefs,
    query_model_name,
)
from ..products.name_matching import compatible_price_name
from ..products.product_metadata import DANAWA_BROWSE_DEFAULT_QUERIES, normalize_browse_part_type
from ..products.product_parsing import clean_visible_text, normalize_text
from ..products.product_search import product_matches_query
from .listing_parser import compuzone_products, danawa_products
from .market_catalog import remember_products, saved_products
from .price_age import is_current, seen_at
from .quote_rules import COMPUZONE_CATEGORY_IDS, market_component_name_valid, retail_quote_valid
from .retailer_pages import read_compuzone_page, read_danawa_page

logger = logging.getLogger(__name__)

PROVIDERS = ('danawa', 'compuzone')
PROVIDER_LABELS = {'danawa': '다나와', 'compuzone': '컴퓨존'}
# How many products one page of a retailer lists.
PAGE_SIZES = {'danawa': 40, 'compuzone': 20}
# A rendered result page is large and may be redirected first; the deadline of
# the whole search still applies on top.
PAGE_SECONDS = 8.0
MAX_PAGE_BYTES = 8_000_000
PAGE_CACHE_SECONDS = 300

_LANGUAGES = 'ko-KR,ko;q=0.9,en-US;q=0.7,en;q=0.6'
_HEADERS = {
    'danawa': {'User-Agent': 'PCBuilderBot/1.0', 'Accept-Language': _LANGUAGES, 'Referer': 'https://search.danawa.com/'},
    'compuzone': {
        'User-Agent': ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
                       '(KHTML, like Gecko) Chrome/125.0 Safari/537.36'),
        'Accept-Language': _LANGUAGES, 'Referer': 'https://www.compuzone.co.kr/'},
}
_ENCODINGS = {'danawa': 'utf-8', 'compuzone': 'cp949'}

_CPU_MARKETING = re.compile(r'\b(?:AMD|Intel|Core|Ryzen)\b', re.I)
_CPU_CLASS = re.compile(r'\b[3579]\s+(?=\d{4,5})')

_retail_flight = SingleFlight(max_pending=128)
_retail_cache_lock = RLock()


def danawa_browse_url(query: str, page: int = 1, limit: int = 40) -> str:
    """Build the address of a result page in Danawa's default order."""
    return 'https://search.danawa.com/?' + urlencode({
        'query': query, 'tab': 'goods', 'adult': '0', 'page': max(1, page), 'volumeType': 'allvs',
        'limit': max(1, min(40, limit)),
        # Danawa labels saveDESC "인기상품순": by popularity, not by price.
        'sort': 'saveDESC', 'list': 'list', 'boost': 'Y',
    })


def compuzone_browse_url(part_type: str, query: str = '', page: int = 1, limit: int = 40) -> str:
    """Build the address that the shop's own category page loads its products from."""
    return 'https://www.compuzone.co.kr/product/product_list.php?' + urlencode({
        'actype': 'getList', 'BigDivNo': '9' if part_type == 'software' else '4',
        'MediumDivNo': COMPUZONE_CATEGORY_IDS.get(part_type, ''), 'DivNo': '0',
        'PageCount': limit, 'StartNum': (page - 1) * limit, 'PageNum': page,
        'ScrollPage': 1, 'PreOrder': 'recommand', 'lvm': 'L',
        'ProductType': 'list', 'splist_kw': query,
    })


def _market_fetch_html(url: str, provider: str, timeout: float = PAGE_SECONDS) -> str:
    page = download(url, allowed=retailer_url, timeout=timeout, max_bytes=MAX_PAGE_BYTES, truncate=True,
                    headers=_HEADERS[provider])
    return page.text(_ENCODINGS[provider])


def provider_of(item: Mapping[str, Any]) -> str:
    return 'compuzone' if 'compuzone' in str(item.get('url') or '') else 'danawa'


def _found_by(part_type: str, query: str, item: Dict[str, Any], exact: bool) -> bool:
    """Whether a search for the query should list the product.

    Free text accepts partial names and suffixes; a price quote needs the
    exact product.
    """
    if not query:
        return True
    series = gpu_series_key(query) if part_type == 'gpu' else ''
    if series:
        return gpu_search_metadata(item).get('series') == series
    return compatible_price_name(query, item['name']) if exact else product_matches_query(query, item)


@dataclass(frozen=True)
class _PageRequest:
    """One result page of one retailer."""
    part_type: str
    query: str
    page: int
    limit: int
    provider: str
    exact_query: bool = False

    @property
    def key(self) -> Tuple[Any, ...]:
        return (self.part_type, normalize_text(self.query), self.page, self.limit, self.provider, self.exact_query)

    @property
    def search_text(self) -> str:
        # The shops do not know AMD's generations as a name of their products:
        # search the whole family and pick the generation from the results.
        if self.part_type == 'gpu' and gpu_series_key(self.query).startswith('RX '):
            return '라데온'
        return self.query or DANAWA_BROWSE_DEFAULT_QUERIES[self.part_type]

    @property
    def url(self) -> str:
        if self.provider == 'danawa':
            return danawa_browse_url(self.search_text, self.page, self.limit)
        return compuzone_browse_url(self.part_type, self.search_text if self.query else '', self.page, self.limit)

    def answer(self, **fields: Any) -> Dict[str, Any]:
        return {'provider': self.provider, 'page': self.page, 'source_url': self.url, 'items': [],
                'total': None, 'has_more': False, 'cached': False, **fields}


def market_source_page(part_type: str, query: str, page: int, limit: int, provider: str, refresh: bool = False,
                        timeout: float = PAGE_SECONDS, persist: bool = True, exact_query: bool = False) -> Dict[str, Any]:
    """Return one result page of a retailer; identical requests at the same time share one download."""
    request = _PageRequest(part_type, query, page, limit, provider, bool(exact_query))
    return _retail_flight.run(
        (request.key, bool(refresh), bool(persist)),
        lambda: _read_source_page(request, bool(refresh), timeout, persist), timeout=max(.001, timeout))


def _read_source_page(request: _PageRequest, refresh: bool, timeout: float, persist: bool) -> Dict[str, Any]:
    with _retail_cache_lock:
        cached = state.MARKET_BROWSE_CACHE.get(request.key)
    if cached and not refresh and _age_seconds(cached) < PAGE_CACHE_SECONDS:
        return _repeated_page(cached['payload'])
    started = time.monotonic()
    try:
        page = _live_page(request, timeout)
    except (OSError, ValueError) as error:
        logger.warning(
            'Retailer %s request failed (%s; type=%s query=%r page=%d elapsed=%.2fs): %s',
            request.provider, type(error).__name__, request.part_type, request.search_text,
            request.page, time.monotonic() - started, error)
        return _page_without_retailer(request, error, cached)
    with _retail_cache_lock:
        state.MARKET_BROWSE_CACHE[request.key] = {'fetched_at': datetime.now(timezone.utc), 'payload': page}
    if persist:
        remember_products(request.part_type, page['items'])
    return page


def _age_seconds(cached: Dict[str, Any]) -> float:
    fetched_at = cached['fetched_at']
    if fetched_at.tzinfo is None:
        fetched_at = fetched_at.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - fetched_at).total_seconds()


def _live_page(request: _PageRequest, timeout: float) -> Dict[str, Any]:
    html = _market_fetch_html(request.url, request.provider, timeout)
    if request.provider == 'danawa':
        page = read_danawa_page(html, request.url, page=request.page, limit=request.limit)
        products = danawa_products(page.products, request.part_type)
    else:
        page = read_compuzone_page(html, limit=min(PAGE_SIZES['compuzone'], request.limit))
        products = compuzone_products(page.products, request.part_type)
    if not page.recognized:
        raise ValueError('The retailer returned an unrecognized page')
    if request.part_type == 'gpu':
        products = [{**item, **gpu_search_metadata(item)} for item in products]
    items = [item for item in products if market_component_name_valid(request.part_type, item['name'])
             and _found_by(request.part_type, request.query, item, request.exact_query)]
    return request.answer(status='live' if items else 'empty', items=items, has_more=page.has_more)


def _repeated_page(page: Dict[str, Any]) -> Dict[str, Any]:
    items = current_rows(page['items'], cached=True)
    status = 'stale' if any(row.get('price_stale') for row in items) else 'cached' if items else page['status']
    return {**page, 'items': items, 'status': status, 'cached': True}


def current_rows(rows: Iterable[Dict[str, Any]], cached: bool = False) -> List[Dict[str, Any]]:
    """Copy the rows with the price status that their age allows now."""
    result = []
    for source in rows:
        row = dict(source)
        if not is_current(seen_at(row)):
            row.update(price_status='stale', price_stale=True, price_verified=False, stale=True)
        elif cached and row.get('price_status') == 'verified':
            row['price_status'] = 'cached'
        result.append(row)
    return result


def _page_without_retailer(request: _PageRequest, error: Exception, cached: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Answer a failed request with prices seen earlier, marked as such, or explain the failure."""
    if cached and cached['payload'].get('items'):
        items = [{**item, 'price_status': 'stale', 'price_stale': True, 'price_verified': False,
                  'price_source': request.provider + '_stale'} for item in cached['payload']['items']]
        return {**cached['payload'], 'status': 'stale', 'items': items, 'cached': True,
                'error': '판매처 응답 지연으로 이전 확인 가격을 표시합니다.'}
    saved = saved_market_page(request.part_type, request.query, request.page, request.limit,
                              request.provider, exact_query=request.exact_query)
    if saved['items']:
        return request.answer(**saved, error='판매처 연결 지연으로 저장된 확인 가격을 표시합니다.')
    timeouts = (TimeoutError, SocketTimeout)
    timed_out = isinstance(error, timeouts) or isinstance(getattr(error, 'reason', None), timeouts)
    return request.answer(
        status='unavailable', query_failed=isinstance(error, ValueError),
        error_kind='timeout' if timed_out else 'upstream',
        error='판매처 조회 제한 시간을 초과했습니다.' if timed_out else
              f'{PROVIDER_LABELS[request.provider]} 상품 목록을 불러오지 못했습니다.')


def saved_market_page(part_type: str, query: str, page: int, limit: int, provider: str,
                      exact_query: bool = False) -> Dict[str, Any]:
    """Return products seen earlier with their original dates, for when a retailer does not answer."""
    rows = [item for item in saved_products(part_type)
            if provider_of(item) == provider and market_component_name_valid(part_type, item['name'])
            and _found_by(part_type, query, item, exact_query)]
    start = (page - 1) * limit
    items = rows[start:start + limit]
    status = 'stale' if any(item.get('price_stale') for item in items) else 'cached'
    return {'items': items, 'status': status if items else 'unavailable',
            'total': len(rows), 'has_more': start + limit < len(rows), 'cached': True}


def fetch_market_top_product(query: Any, part_type: Any = '', timeout: float = 2.5, *,
                             makers: Any = None, source: str = 'all') -> Optional[Dict[str, Any]]:
    """Return the cheapest current offer of exactly this product, or None."""
    kind = normalize_browse_part_type(part_type)
    if not kind:
        return None
    providers = [source] if source in PROVIDERS else list(PROVIDERS)
    preferred = normalize_gpu_maker_prefs(makers)
    text = _shop_search_text(query, kind)
    with ThreadPoolExecutor(max_workers=len(providers)) as executor:
        pages = list(executor.map(
            lambda provider: market_source_page(kind, text, 1, 20, provider, False, timeout, exact_query=True), providers))
    offers = [
        (item, page) for page in pages if page.get('status') in ('live', 'cached') for item in page['items']
        if compatible_price_name(query, item['name'])
        and (not preferred or gpu_maker_normalize(item['name']) in preferred)
        and retail_quote_valid(kind, query, item)
    ]
    if not offers:
        return None
    best, page = min(offers, key=lambda offer: offer[0]['price'])
    return {**best, 'matched_by': 'market_exact_model', 'search_url': page['source_url']}


def _shop_search_text(query: Any, kind: str) -> str:
    if kind == 'gpu':
        return query_model_name(query)
    text = clean_visible_text(query)
    if kind == 'cpu':
        # Korean shops index processors by model number rather than by the
        # English product line. The full name still validates every result.
        text = clean_visible_text(_CPU_CLASS.sub('', _CPU_MARKETING.sub(' ', text)))
    return text
