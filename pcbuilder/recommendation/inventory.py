"""The products that a recommendation may contain: on sale now, with known specifications and a real photograph."""
from __future__ import annotations

from concurrent.futures import as_completed, Future, ThreadPoolExecutor, TimeoutError
from typing import Any, Dict, Iterable, List, Tuple

from ..catalogs.part_catalog import CPU_CATALOG
from ..common.numbers import safe_int
from ..hardware.component_compatibility import memory_facts, useful_boards
from ..hardware.power_requirements import useful_supplies, with_known_cables
from ..products.graphics_names import gpu_maker_normalize
from ..products.product_images import fetch_product_image, retailer_image_url
from ..products.product_pages import product_page_key
from ..shops import product_browser
from ..shops.market_catalog import saved_products
from ..shops.quote_rules import retail_quote_valid, verified_price_info
from .component_quality import component_quality, is_nvme, recognized_brand
from .parts import is_desktop_cpu, is_recommendable_gpu, memory_platforms, Part
from .policy import cpu_allowed, gpu_preference, gpu_product_band, preferred_ram_brand
from .ranking import BUILD_KINDS

_REQUIRED_FIELDS = {
    'cpu': ('perf', 'socket', 'tdp'),
    'gpu': ('perf_1080', 'perf_1440', 'perf_2160', 'vram', 'tdp'),
    'ram': ('type', 'gb', 'speed'),
    'mb': ('socket', 'ram_type'),
    'psu': ('watt',),
    'storage': ('capacity',),
}
_PHOTO_TYPES = {'image/jpeg', 'image/png', 'image/webp', 'image/gif', 'image/avif'}
_SEARCH_RESULTS = 40
_SIMILAR_PRODUCTS = 2  # Of those that a build would not tell apart.
_MOST_PRODUCTS = {'cpu': 128, 'gpu': 128, 'ram': 48, 'storage': 48}
_PHOTO_SECONDS = 12


def verified_recommendation_inventory() -> Dict[str, List[Part]]:
    """Only observed retail SKUs with usable specs and a fetched real photograph."""
    inventory: Dict[str, List[Part]] = {kind: [] for kind in BUILD_KINDS}
    early, photographers = ThreadPoolExecutor(max_workers=4), ThreadPoolExecutor(max_workers=16)
    try:
        for photo in as_completed(_request_photos(early, photographers), timeout=_PHOTO_SECONDS):
            kind, part, available = photo.result()
            if available:
                inventory[kind].append(part)
    except TimeoutError:
        pass  # Incomplete photo verification never creates a recommendation candidate.
    finally:
        early.shutdown(wait=False, cancel_futures=True)
        photographers.shutdown(wait=False, cancel_futures=True)
    for parts in inventory.values():
        parts.sort(key=lambda part: (part['price'], part['id']))
    return inventory


def _request_photos(early: ThreadPoolExecutor, photographers: ThreadPoolExecutor) -> List[Future]:
    """Look for offers of every kind at once, and for the photographs of those that are found.

    A bounded amount of photo work overlaps with the seller lookup. At handover,
    running work is retained but queued photos move to the original category
    order, so a fast GPU batch cannot starve a later CPU/board category.
    """
    requested: Dict[str, List[Tuple[Part, Future]]] = {}
    with ThreadPoolExecutor(max_workers=len(BUILD_KINDS)) as sellers:
        searches = {sellers.submit(_offers, kind): kind for kind in BUILD_KINDS}
        for search in as_completed(searches):
            kind = searches[search]
            requested[kind] = [(part, early.submit(_photographed, kind, part)) for part in search.result()]
    return [photographers.submit(_photographed, kind, part) if photo.cancel() else photo
            for kind in BUILD_KINDS for part, photo in requested[kind]]


def _photographed(kind: str, part: Part) -> Tuple[str, Part, bool]:
    photo = fetch_product_image(part['image_url'])
    return kind, part, bool(photo) and photo[1] in _PHOTO_TYPES


def _offers(kind: str) -> List[Part]:
    """Return the current offers of one kind that a build may contain, without near duplicates."""
    found = product_browser.market_products_response(kind, source='all', limit=_SEARCH_RESULTS)['items']
    rows = {product_page_key(row.get('url')): dict(row) for row in (*saved_products(kind), *found)}
    usable = sorted((row for row in rows.values() if _is_usable(kind, row)),
                    key=lambda row: (-_quality(kind, row), _price(row)))
    for row in usable:
        row['scraped_at'] = row.get('price_checked_at') or row.get('scraped_at')
    varied = _varied(kind, usable)
    # Of these only the ones count that a build would get; cheap or
    # numerous products must not crowd out the few that fit a fast one.
    if kind == 'psu':
        return useful_supplies(with_known_cables(varied, rows.values()), _price)
    if kind == 'mb':
        return useful_boards(varied, (cpu for cpu in CPU_CATALOG if is_desktop_cpu(cpu) and cpu_allowed(cpu)), _price)
    return _across_prices(varied, _MOST_PRODUCTS[kind])


def _price(row: Part) -> int:
    return safe_int(row.get('price'), 0)


def _is_usable(kind: str, row: Part) -> bool:
    name = row.get('product_name') or row.get('name') or ''
    if not (verified_price_info(row) and retail_quote_valid(kind, name, row)
            and all(row.get(field) for field in _REQUIRED_FIELDS[kind]) and retailer_image_url(row.get('image_url'))):
        return False
    if kind == 'cpu':
        return cpu_allowed(row)
    if kind == 'gpu':
        return is_recommendable_gpu(row)
    # Laptop and server modules do not fit a desktop board.
    return kind != 'ram' or not memory_facts(row).module


def _quality(kind: str, row: Part) -> float:
    if kind == 'gpu':
        return gpu_preference(row)
    return component_quality(row, kind) if kind in {'ram', 'storage'} else 0


def _similar(kind: str, row: Part) -> Tuple[Any, ...]:
    """Return what products have in common that a build would not tell apart."""
    if kind in {'cpu', 'gpu'}:
        name = row.get('product_name') or row.get('name') or ''
        model = row.get('performance_ref_id') or name
        return (model, gpu_maker_normalize(name), gpu_product_band(row)) if kind == 'gpu' else (model,)
    specifications = tuple(row.get(field) for field in _REQUIRED_FIELDS[kind])
    if kind == 'ram':
        return (*specifications, preferred_ram_brand(row), memory_platforms(row))
    if kind == 'storage':
        return (*specifications, recognized_brand(row, kind), is_nvme(row), round(component_quality(row, kind), 2))
    return specifications


def _varied(kind: str, rows: Iterable[Part]) -> List[Part]:
    """Keep platform/capacity diversity without downloading every retailer SKU."""
    groups: Dict[Tuple[Any, ...], List[Part]] = {}
    for row in rows:
        group = groups.setdefault(_similar(kind, row), [])
        if len(group) < _SIMILAR_PRODUCTS or kind in {'mb', 'psu'}:
            group.append(row)
        elif kind == 'ram' and _price(row) < _price(group[-1]):
            # Quality-first sorting must not eliminate affordable modules
            # before the premium penalty and budget can be evaluated.
            # First is the best specification; second retains the cheapest.
            group[-1] = row
    return [row for group in groups.values() for row in group]


def _across_prices(rows: List[Part], most: int) -> List[Part]:
    """Sample across the price range instead of discarding all later/high-end models."""
    if len(rows) <= most:
        return rows
    rows = sorted(rows, key=_price)
    return [rows[round(index * (len(rows) - 1) / (most - 1))] for index in range(most)]
