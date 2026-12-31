"""The price of a part: its own when just seen at a shop, a stored one, or a new search."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError, as_completed
import logging
import math
from typing import Any, Dict, Iterator, List, Optional, Tuple

from .. import runtime as state
from ..common.numbers import safe_int
from ..common.url_safety import safe_external_url
from ..products.graphics_names import normalize_gpu_maker_prefs
from ..products.performance_index import component_performance_index
from ..products.product_images import retailer_image_url
from ..products.product_metadata import normalize_browse_part_type
from ..products.product_parsing import canonical_name, normalize_text
from ..shops import retail
from ..shops.quote_rules import danawa_search_url, verified_price_info
from . import database

logger = logging.getLogger(__name__)
PartKey = Tuple[str, str]

MAX_LOOKUPS = 20
_WORKERS = 6
_SEARCH_SECONDS = 2.5
_SUMMARY_FIELDS = {
    'cpu': ('socket', 'vendor', 'tdp', 'cores', 'threads'),
    'gpu': ('vram', 'tdp', 'vendor', 'perf_1080', 'perf_1440', 'perf_2160'),
    'ram': ('brand', 'type', 'gb', 'speed'),
    'mb': ('socket', 'ram_type', 'brand'),
    'psu': ('brand', 'recommendedWatt', 'watt'),
    'storage': ('brand', 'capacity'),
    'hdd': ('brand', 'capacity', 'rpm'),
    'case': ('brand', 'form_factor', 'color'),
    'software': ('brand', 'license'),
}


def _stored_quote(part: Dict[str, Any], part_type: str) -> Optional[Dict[str, Any]]:
    quote = database.db_lookup_price_info(part, part_type)
    return quote if quote and not quote.get('stale') else None


def part_price(part: Dict[str, Any], part_type: str) -> int:
    """Return the price just seen at a shop, else the newest stored one, else the reference price."""
    if verified_price_info(part):
        return safe_int(part.get('price'), 0)
    return database.db_lookup_price(part, part_type) or safe_int(part.get('price'), 0)


def summarize_part(part: Dict[str, Any], part_type: str) -> Dict[str, Any]:
    """Describe a part with its best known price, and say where that price comes from."""
    own_price = safe_int(part.get('price'), 0)
    observed = verified_price_info(part)
    stored = None if observed else _stored_quote(part, part_type)
    quote = part if observed else stored or {}
    price = own_price if observed or quote.get('price') is None else quote['price']
    performance, metric = component_performance_index(part, part_type)

    def known(field: str, default: Any = None) -> Any:
        return quote.get(field) or part.get(field) or default

    summary = {
        'id': part.get('id'),
        'performance_ref_id': part.get('performance_ref_id') or part.get('id'),
        'name': part.get('name'),
        'product_name': (quote.get('product_name') or quote.get('name')
                         or part.get('product_name') or part.get('name')),
        'price': price,
        'base_price': safe_int(part.get('base_price'), 0) or own_price,
        'tier': part.get('tier'),
        'shop': known('shop', 'Catalog'),
        'url': known('url') or danawa_search_url(part.get('name')),
        'image_url': known('image_url') or database.part_image_endpoint(part, part_type),
        'currency': known('currency', 'KRW'),
        'price_source': known('price_source', 'db' if stored else 'catalog_search'),
        'price_source_label': ((stored or {}).get('matched_by') or part.get('price_source_label')
                               or ('db' if stored else 'catalog')),
        'performance_index': round(performance, 1),
        'performance_metric': metric,
        'value_per_10000krw': 0.0 if price <= 0 else round(performance / max(1.0, price / 10000.0), 3),
        'scraped_at': (part.get('price_checked_at') if observed else None) or known('scraped_at'),
        'verified': bool(observed or stored),
        'price_status': ((part.get('price_status') or 'verified') if observed else 'verified' if stored
                         else 'estimated' if price > 0 else 'unavailable'),
    }
    summary.update({field: part.get(field) for field in _SUMMARY_FIELDS.get(part_type, ())})
    if part_type == 'psu':
        summary['recommendedWatt'] = part.get('watt')
    return summary


def _own_quote(part: Dict[str, Any]) -> Dict[str, Any]:
    """Return the price that a part already carries from a shop."""
    return {
        'price': safe_int(part.get('price'), 0),
        'url': part.get('url'),
        'image_url': part.get('image_url'),
        'shop': part.get('shop') or 'Danawa',
        'currency': part.get('currency') or 'KRW',
        'price_source': part['price_source'],
        'matched_by': part.get('price_source_label') or 'danawa_top',
        'product_name': part.get('product_name') or part.get('name'),
        'scraped_at': part.get('price_checked_at') or part.get('scraped_at'),
        'verified': True,
        'price_status': part.get('price_status') or 'verified',
    }


def resolve_recommendation_price_cache(wanted: Dict[PartKey, Tuple[Dict[str, Any], str]],
                                       gpu_maker_prefs: Any = None) -> Dict[PartKey, Optional[Dict[str, Any]]]:
    """Return a current price of each part, asking the shops only for those without one."""
    makers = normalize_gpu_maker_prefs(gpu_maker_prefs)
    resolved: Dict[PartKey, Optional[Dict[str, Any]]] = {}
    missing: Dict[PartKey, Tuple[Dict[str, Any], str, List[str]]] = {}
    for key, (part, part_type) in wanted.items():
        # A wanted manufacturer names a different product than the stored model price.
        makers_of_part = makers if normalize_text(part_type) == 'gpu' else []
        resolved[key] = (_own_quote(part) if verified_price_info(part)
                         else None if makers_of_part else _stored_quote(part, part_type))
        if resolved[key] is None:
            missing[key] = (part, part_type, makers_of_part)
    resolved.update(_search_prices(missing))
    return resolved


def _search_prices(missing: Dict[PartKey, Tuple[Dict[str, Any], str, List[str]]]) -> Dict[PartKey, Dict[str, Any]]:
    """Search the shops for several parts at a time; a part without a usable offer is left out."""
    found: Dict[PartKey, Dict[str, Any]] = {}
    executor = ThreadPoolExecutor(max_workers=_WORKERS)
    try:
        searches = {
            executor.submit(retail.fetch_market_top_product, database.market_lookup_name(part, part_type),
                            part_type, _SEARCH_SECONDS, makers=makers): (key, part, part_type)
            for key, (part, part_type, makers) in missing.items()}
        # Searches queued behind the workers need a time window of their own.
        for search in as_completed(searches, timeout=3.0 * max(1, math.ceil(len(searches) / _WORKERS))):
            key, part, part_type = searches[search]
            try:
                offer = search.result()
                if offer and safe_int(offer.get('price'), 0) > 0:
                    found[key] = database.store_danawa_price(part, part_type, offer)
            except Exception:
                logger.warning('Price search failed for %s', key, exc_info=True)
    except TimeoutError:
        pass  # The parts found so far still have their price.
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    return found


def _requested_parts(body: Any) -> Iterator[Tuple[Dict[str, Any], str]]:
    """Yield the named items of a request with their kind."""
    items = body.get('items') if isinstance(body, dict) else None
    for item in items[:MAX_LOOKUPS] if isinstance(items, list) else ():
        if isinstance(item, dict) and item.get('name'):
            yield item, normalize_text(item.get('part_type') or item.get('type') or 'part')


def _described(item: Dict[str, Any], part_type: str, **price: Any) -> Dict[str, Any]:
    """Answer for one requested item; links from the request are only repeated if they are safe."""
    return {
        'id': item.get('id'),
        'type': part_type,
        'name': item.get('name'),
        'currency': 'KRW',
        'scraped_at': None,
        **price,
        'url': price.get('url') or safe_external_url(item.get('url')) or danawa_search_url(item.get('name')),
        'image_url': (price.get('image_url') or retailer_image_url(item.get('image_url'))
                      or database.part_image_endpoint(item, part_type)),
    }


def price_lookup_response(body: Dict[str, Any]) -> Dict[str, Any]:
    requested = list(_requested_parts(body))
    makers = (body.get('gpu_brands') or body.get('gpu_makers') or body.get('gpu_brand_prefs')
              if isinstance(body, dict) else None)
    # Request metadata is not evidence that the supplied price is current.
    prices = resolve_recommendation_price_cache({
        (part_type, canonical_name(item['name'])):
            ({**item, 'price_source': ''}, normalize_browse_part_type(part_type) or part_type)
        for item, part_type in requested}, makers)
    return {
        'results': [_price_result(item, part_type, prices.get((part_type, canonical_name(item['name']))))
                    for item, part_type in requested],
        'db_loaded': state.DB_CACHE.get('loaded', False),
        'db_summary': state.DB_CACHE.get('summary', {}),
    }


def _price_result(item: Dict[str, Any], part_type: str, quote: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not quote:
        return _described(item, part_type, price=None, price_source='unavailable',
                          price_status='unavailable', verified=False, shop=None)
    verified = verified_price_info(quote)
    return _described(
        item, part_type,
        product_name=quote.get('product_name') or quote.get('name'),
        price=safe_int(quote.get('price'), 0),
        shop=quote.get('shop') or 'Danawa',
        currency=quote.get('currency') or 'KRW',
        url=quote.get('url'),
        image_url=quote.get('image_url'),
        scraped_at=quote.get('scraped_at'),
        price_source=quote.get('price_source') or 'danawa_top',
        price_status=('cached' if quote.get('price_status') == 'cached' else 'verified') if verified else 'stale',
        verified=verified,
    )


def product_search_response(body: Dict[str, Any]) -> Dict[str, Any]:
    """Like price_lookup_response, with the requested price as an estimate where no shop has one."""
    payload = price_lookup_response(body)
    results = [row for row in payload['results'] if safe_int(row.get('price'), 0) > 0]
    found = {row['id'] for row in results}
    for item, part_type in _requested_parts(body):
        price = safe_int(item.get('base_price'), 0) or safe_int(item.get('price'), 0)
        if price > 0 and item.get('id') not in found:
            results.append(_described(
                item, part_type, product_name=item.get('product_name') or item.get('name'), price=price,
                shop=item.get('shop') or 'Catalog', currency=item.get('currency') or 'KRW',
                scraped_at=item.get('scraped_at'), price_source='catalog_fallback',
                price_status='estimated', verified=False))
    return {**payload, 'results': results, 'source': 'danawa_compuzone_lookup'}
