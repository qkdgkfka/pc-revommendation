"""The product browser: searches over the live pages of the retailers and the products seen earlier."""
from __future__ import annotations

from dataclasses import dataclass
import secrets
import time
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set, Tuple

from .. import runtime as state
from ..catalogs.part_catalog import CATALOGS
from ..common.numbers import safe_int
from ..products.graphics_names import (
    gpu_exact_model_key,
    gpu_maker_label,
    gpu_search_metadata,
    gpu_series_key,
    normalize_gpu_maker_prefs,
    query_model_name,
)
from ..products.product_filters import (
    clean_filters,
    enrich as enrich_product,
    facets as product_facets,
    matches_specs,
    normalize_specs,
)
from ..products.product_metadata import DANAWA_BROWSE_DEFAULT_QUERIES, normalize_browse_part_type
from ..products.product_pages import product_page_key
from ..products.product_parsing import clean_visible_text, normalize_text
from ..products.product_search import product_matches_query
from . import retail
from .market_catalog import from_saved_products, with_price_status
from .market_search import ProductPager, RetailQueryStream, SEARCH_SECONDS
from .quote_rules import market_component_name_valid

Row = Dict[str, Any]

SORT_LABELS = {'popular': '검색처 기본순', 'price_asc': '낮은 가격순', 'price_desc': '높은 가격순', 'name': '제품명순'}
SEARCH_CACHE_SECONDS = 300
MAX_SEARCHES = 128


@from_saved_products
def _prepared(kind: str, rows: Iterable[Row]) -> List[Row]:
    """Add to the saved products what a search compares and what the filters count."""
    return [{**row, **(gpu_search_metadata(row) if kind == 'gpu' else {}), 'specs': normalize_specs(row, kind)}
            for row in rows]


@from_saved_products
def _listable(kind: str, _rows: Iterable[Row]) -> List[Row]:
    return [row for row in _prepared(kind) if market_component_name_valid(kind, row['name'])]


@from_saved_products
def _saved_chipsets(kind: str, _rows: Iterable[Row]) -> Dict[str, Set[str]]:
    """Return the chipsets of the saved graphics cards by their generation."""
    chipsets: Dict[str, Set[str]] = {}
    for row in _prepared(kind):
        if row.get('chipset'):
            chipsets.setdefault(row.get('series', ''), set()).add(row['chipset'])
    return chipsets


def facets_with_saved(kind: str, products: Iterable[Row], selected: Optional[Dict[str, List[str]]] = None) -> List[Row]:
    """Count the filter options of the given and the saved products, each product once."""
    rows = {row.get('id'): row for row in (*_listable(kind), *products)}
    return product_facets(kind, rows.values(), selected)


@dataclass(frozen=True)
class ProductSearch:
    """One search of the product browser, with every criterion in its canonical form."""
    kind: str
    source: str
    query: str
    limit: int
    sort: str
    series: str
    model: str
    makers: Tuple[str, ...]
    vendors: Tuple[str, ...]
    vrams: Tuple[int, ...]
    filters: Dict[str, List[str]]
    persist: bool

    @classmethod
    def parse(cls, part_type: Any, source: Any, query: Any, limit: Any, persist: bool,
              criteria: Mapping[str, Any]) -> Optional[ProductSearch]:
        """Return None for an unknown kind of part or retailer."""
        kind = normalize_browse_part_type(part_type)
        source = normalize_text(source) or 'all'
        if not kind or source not in ('all', *retail.PROVIDERS):
            return None
        query = clean_visible_text(query)[:120]
        sort = criteria.get('sort')
        return cls(
            kind=kind,
            source=source,
            query=query,
            limit=max(1, min(100, safe_int(limit, 50))),
            sort=sort if sort in SORT_LABELS else 'popular',
            series=gpu_series_key(criteria.get('series')) or (gpu_series_key(query) if kind == 'gpu' else ''),
            model=str(criteria.get('model') or ''),
            makers=tuple(normalize_gpu_maker_prefs(criteria.get('maker') or '')),
            vendors=tuple(value.lower() for value in str(criteria.get('vendor') or '').split(',') if value),
            vrams=tuple(safe_int(value) for value in str(criteria.get('vram') or '').split(',') if value),
            filters=clean_filters(kind, criteria.get('filters')),
            persist=persist,
        )

    @property
    def key(self) -> Tuple[Any, ...]:
        """Identify searches that find the same products, whatever order their choices came in."""
        return (self.kind, normalize_text(self.query), self.source, self.limit, self.series, self.model_key,
                tuple(sorted(self.makers)), self.sort, tuple(sorted(self.vendors)), tuple(sorted(self.vrams)),
                tuple((name, tuple(values)) for name, values in sorted(self.filters.items())), self.persist)

    @property
    def model_key(self) -> str:
        return gpu_exact_model_key(self.model)

    @property
    def providers(self) -> Tuple[str, ...]:
        return retail.PROVIDERS if self.source == 'all' else (self.source,)

    @property
    def text(self) -> str:
        """What to type into the search field of a shop."""
        return self.query or (query_model_name(self.model) if self.model_key else self.series)

    def shop_queries(self) -> List[str]:
        """Return the searches that together find every wanted product.

        A shop may not know a generation such as "RTX 50". The chipsets known
        from the reference and saved products name real models of it.
        """
        queries = [self.text]
        if self.kind != 'gpu' or not self.series or self.model_key:
            return queries
        reference = (gpu_search_metadata(card) for card in CATALOGS.get('gpu', []))
        chipsets = {card['chipset'] for card in reference if card.get('series') == self.series}
        chipsets |= _saved_chipsets('gpu').get(self.series, set())
        prefix = self.query if self.query and not gpu_series_key(self.query) else ''
        queries += [f'{prefix} {chipset}'.strip() for chipset in sorted(chipsets)]
        maker = f'{gpu_maker_label(self.makers[0])} ' if len(self.makers) == 1 else ''
        return [maker + query for query in dict.fromkeys(queries)]

    def matches(self, item: Row) -> bool:
        """Whether the search is looking for a product that a retailer listed."""
        return (market_component_name_valid(self.kind, item.get('product_name') or item.get('name') or '')
                and self._wants(item, normalize_specs(item, self.kind)))

    def _wants(self, item: Row, specs: Row) -> bool:
        if not matches_specs(specs, self.filters) or self.kind == 'gpu' and not self._wants_graphics_card(item):
            return False
        return not self.query or bool(gpu_series_key(self.query)) or product_matches_query(self.query, item)

    def _wants_graphics_card(self, item: Row) -> bool:
        card = gpu_search_metadata(item)
        return ((not self.series or card.get('series') == self.series)
                and (not self.model_key or gpu_exact_model_key(card.get('chipset')) == self.model_key)
                and (not self.makers or card.get('manufacturer') in self.makers)
                and (not self.vendors or str(item.get('vendor') or '').lower() in self.vendors)
                and (not self.vrams or safe_int(item.get('vram')) in self.vrams))

    def saved(self) -> List[Row]:
        """Return the wanted products among those seen earlier."""
        return with_price_status(row for row in _listable(self.kind)
                                 if retail.provider_of(row) in self.providers and self._wants(row, row['specs']))

    def pager(self, refresh: bool) -> ProductPager:
        """Start a new search at the retailers."""
        def fetch(provider: str, page: int, deadline: float, query: str = self.text) -> Row:
            timeout = min(retail.PAGE_SECONDS, max(.001, deadline - time.monotonic()))
            return retail.market_source_page(self.kind, query, page, retail.PAGE_SIZES[provider], provider,
                                             refresh, timeout, self.persist)

        queries = self.shop_queries()
        if len(queries) > 1:
            fetch_page = RetailQueryStream(
                self.providers, queries, lambda provider, query, page, deadline: fetch(provider, page, deadline, query)).next
        else:
            fetch_page = fetch
        return ProductPager(self.providers, fetch_page, self.saved, self.matches, _product_identity, self.sort)

    def saved_pager(self) -> ProductPager:
        """List only products seen earlier, in the order in which the shops would show them."""
        def in_shop_order() -> List[Row]:
            return sorted(self.saved(), key=lambda row: (safe_int(row.get('source_rank'), 10_000),
                                                         retail.PROVIDERS.index(retail.provider_of(row))))

        return ProductPager((), None, in_shop_order, self.matches, _product_identity, self.sort)


def _product_identity(item: Row) -> Any:
    return product_page_key(item.get('url')) or item.get('id')


def market_products_response(part_type: Any, query: Any = '', page: Any = 1, limit: Any = 50, refresh: Any = False,
                             source: Any = 'all', persist: bool = True, cursor: Any = '', saved_only: bool = False,
                             **criteria: Any) -> Row:
    """Return one page of the product browser.

    The criteria are series, model, maker, vendor and vram of a graphics card,
    the specification filters of any part, and the sort order. With saved_only
    the answer comes at once from products seen earlier, for a visitor who is
    waiting for the retailers.
    """
    search = ProductSearch.parse(part_type, source, query, limit, persist, criteria)
    if search is None:
        return {'ok': False, 'status': 'invalid', 'error': '지원하지 않는 부품 종류 또는 판매처입니다.', 'items': []}
    if saved_only:
        pager = search.saved_pager()
        found = {**pager.page(1, search.limit), 'has_more': False, 'partial': True}
        answer = _describe(search, pager, found, page=1, cursor='', reset=False)
        return answer if answer['ok'] else {**answer, 'ok': True, 'status': 'empty'}
    page = max(1, min(100, safe_int(page, 1)))
    deadline = time.monotonic() + SEARCH_SECONDS
    refresh = refresh is True or normalize_text(refresh) in ('1', 'true', 'yes')
    pager, cursor, restarted = _find_or_start(search, str(cursor or '')[:80], refresh, page)
    if restarted:
        page = 1
    return _describe(search, pager, pager.page(page, search.limit, deadline), page=page, cursor=cursor, reset=restarted)


def _find_or_start(search: ProductSearch, cursor: str, refresh: bool, page: int) -> Tuple[ProductPager, str, bool]:
    """Return the search with its cursor, and whether the visitor's own one is gone.

    A cursor keeps the later pages of one visitor stable while others refresh
    the same search.
    """
    searches = state.MARKET_SEARCH_CACHE
    with state.MARKET_SEARCH_LOCK:
        found = searches.get((search.key, cursor) if cursor else search.key)
        expired = found and time.monotonic() - found[0].created_at > SEARCH_CACHE_SECONDS
        if found and not expired and not (refresh and page == 1):
            return (*found, False)
        started = (search.pager(refresh), secrets.token_urlsafe(12))
        searches[search.key] = searches[(search.key, started[1])] = started
        while len(searches) > MAX_SEARCHES:
            oldest = min(searches.values(), key=lambda entry: entry[0].created_at)
            for key in [key for key, entry in searches.items() if entry is oldest]:
                del searches[key]
        return (*started, bool(cursor))


def _describe(search: ProductSearch, pager: ProductPager, found: Row, *, page: int, cursor: str, reset: bool) -> Row:
    reused = found.get('reused', False)
    items = [enrich_product(row, search.kind) for row in retail.current_rows(found['items'], cached=reused)]
    sources = _source_states(found['results'], items, reused)
    status = _overall_status(items, sources)
    return {
        'ok': status != 'unavailable', 'status': status, 'type': search.kind,
        'query': search.query, 'query_used': search.text or DANAWA_BROWSE_DEFAULT_QUERIES[search.kind],
        'page': page, 'limit': search.limit, 'items': items, 'cursor': cursor, 'reset': reset,
        'total': len(pager.rows) if pager.complete else None,
        'has_more': found['has_more'], 'partial': found['partial'],
        'source': search.source, 'source_status': {name: result['status'] for name, result in sources.items()},
        'source_urls': {name: result['source_url'] for name, result in sources.items()},
        'cached': bool(sources) and all(result['cached'] for result in sources.values()),
        'facets': facets_with_saved(search.kind, pager.rows.values(), search.filters),
        'spec_filters': search.filters,
        'sort': search.sort, 'sort_label': SORT_LABELS[search.sort],
        'filters': {'series': search.series, 'model': search.model, 'maker': list(search.makers),
                    'vendor': list(search.vendors), 'vram': list(search.vrams)},
        'error': next((result['error'] for result in sources.values() if result.get('error')), ''),
        'error_kind': next((result['error_kind'] for result in sources.values() if result.get('error_kind')), ''),
    }


def _source_states(results: Dict[str, Row], items: List[Row], reused: bool) -> Dict[str, Row]:
    """Return each retailer's result with the status that its prices on this page have now."""
    outdated = {retail.provider_of(item) for item in items if item.get('price_stale')}
    states = {}
    for provider, result in results.items():
        status = result['status']
        if reused and status == 'live':
            status = 'cached'
        if provider in outdated:
            status = 'stale'
        states[provider] = {**result, 'status': status, 'cached': reused or result['cached']}
    return states


def _overall_status(items: List[Row], sources: Dict[str, Row]) -> str:
    statuses = {item.get('price_status') for item in items}
    for price_status, status in (('verified', 'live'), ('cached', 'cached'), ('stale', 'stale')):
        if price_status in statuses:
            return status
    answered = any(result['status'] != 'unavailable' for result in sources.values())
    return 'empty' if answered else 'unavailable'
