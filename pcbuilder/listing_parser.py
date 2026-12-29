"""Turn the entries of a retailer's page into products that a visitor can select."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any, Callable, Dict, Iterable, List, Optional
from urllib.parse import urlsplit

from product_metadata import (
    DANAWA_BROWSE_DEFAULT_QUERIES,
    capacity_mb_from_text,
    gpu_exact_model_key,
    infer_brand,
    infer_cpu_metadata,
    infer_gpu_vram,
    infer_hdd_rpm,
    infer_mb_metadata,
    infer_psu_watt,
    normalize_browse_part_type,
    normalize_text,
    parse_ram_metadata,
    safe_int,
)
from recommendation_policy import cpu_vendor
from retailer_pages import ListedProduct, read_compuzone_page, read_danawa_page
from retailer_parsing import danawa_url_category_id
from server_catalogs import CATALOGS
from url_safety import retailer_url

from .performance_index import component_performance_index
from .quote_rules import (
    COMPUZONE_CATEGORY_IDS,
    DANAWA_CATEGORY_IDS,
    HIGHEST_PRICE,
    LOWEST_PRICE,
    danawa_category_matches,
    danawa_name_rejected,
    market_component_name_valid,
)

_CPU_MODEL = re.compile(r'(?<![0-9a-z])(?:[0-9]{3,5}(?:x3d|kf|k|f|x|g|u)?)(?![0-9a-z])')
_LARGEST_OPTION = re.compile(r'최대\s*\d+(?:\.\d+)?\s*(?:tb|gb)\b', re.I)
# What a listing may take over from the reference part with the same performance.
_REFERENCE_FIELDS = {
    'cpu': ('perf', 'socket', 'vendor', 'tdp', 'cores', 'threads'),
    'gpu': ('perf_1080', 'perf_1440', 'perf_2160', 'vram', 'tdp', 'vendor'),
    'ram': ('brand', 'type', 'gb', 'speed'),
}


@dataclass(frozen=True)
class Shop:
    key: str
    name: str
    label: str
    tags: tuple
    # A group page describes all options at once, so its specification cannot
    # tell which capacity one of them has.
    describes_one_product: bool


DANAWA = Shop('danawa', 'Danawa', '다나와', ('danawa_live', 'recommended_order'), describes_one_product=False)
COMPUZONE = Shop('compuzone', 'Compuzone', '컴퓨존', ('compuzone_live',), describes_one_product=True)


def parse_danawa_browse_products(html: str, search_url: str, part_type: str, limit: int = 40) -> List[Dict[str, Any]]:
    return danawa_products(read_danawa_page(html, search_url).products, part_type, limit)


def parse_compuzone_browse_products(html: str, _search_url: str, part_type: str, limit: int = 40) -> List[Dict[str, Any]]:
    return compuzone_products(read_compuzone_page(html).products, part_type, limit)


def danawa_products(entries: Iterable[ListedProduct], part_type: str, limit: int = 600) -> List[Dict[str, Any]]:
    return _products(entries, part_type, DANAWA, _danawa_entry_usable, limit)


def compuzone_products(entries: Iterable[ListedProduct], part_type: str, limit: int = 600) -> List[Dict[str, Any]]:
    return _products(entries, part_type, COMPUZONE, _compuzone_entry_usable, limit)


def _products(entries: Iterable[ListedProduct], part_type: str, shop: Shop,
              usable: Callable[[str, ListedProduct], bool], limit: int) -> List[Dict[str, Any]]:
    kind = normalize_browse_part_type(part_type)
    products: Dict[str, Dict[str, Any]] = {}
    for entry in entries:
        if len(products) >= limit:
            break
        if entry.code not in products and usable(kind, entry):
            products[entry.code] = selectable_product(entry, kind, shop)
    return list(products.values())


def _danawa_entry_usable(kind: str, entry: ListedProduct) -> bool:
    # Only a product page identifies one exact product; links of
    # advertisements can lead somewhere else tomorrow.
    parsed = urlsplit(retailer_url(entry.url))
    if not kind or not entry.name or parsed.hostname != 'prod.danawa.com' or '/info/' not in parsed.path.lower():
        return False
    category_id, allowed = danawa_url_category_id(entry.url), DANAWA_CATEGORY_IDS.get(kind)
    in_category = category_id in allowed if allowed and category_id else danawa_category_matches(kind, entry.category)
    return (in_category and LOWEST_PRICE <= entry.price <= HIGHEST_PRICE
            and not danawa_name_rejected(kind, entry.name, entry.category))


def _compuzone_entry_usable(kind: str, entry: ListedProduct) -> bool:
    host = urlsplit(retailer_url(entry.url)).hostname
    return (bool(kind and entry.name and entry.code.isdigit())
            and host in ('www.compuzone.co.kr', 'compuzone.co.kr')
            and entry.category == COMPUZONE_CATEGORY_IDS.get(kind)
            and LOWEST_PRICE <= entry.price <= HIGHEST_PRICE
            and market_component_name_valid(kind, entry.name))


def selectable_product(entry: ListedProduct, kind: str, shop: Shop = DANAWA) -> Dict[str, Any]:
    """Describe one product at a shop, with the specifications the interface needs."""
    reference = performance_reference_for_danawa_product(kind, entry.name)
    checked_at = datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
    url = retailer_url(entry.url)
    item: Dict[str, Any] = {
        'id': f'{shop.key}_{kind}_{entry.code}',
        'name': entry.name,
        'product_name': entry.name,
        'price': entry.price,
        'base_price': entry.price,
        'tier': _price_tier(reference, entry.price),
        'shop': shop.name,
        'url': url,
        'source_url': url,
        'image_url': entry.image_url,
        'currency': 'KRW',
        'price_source': f'{shop.key}_live',
        'price_source_label': shop.label,
        'price_status': 'verified',
        'price_checked_at': checked_at,
        'scraped_at': checked_at,
        'component_type': kind,
        'source_rank': entry.rank,
        'category': entry.category if shop is DANAWA else DANAWA_BROWSE_DEFAULT_QUERIES[kind],
        'performance_ref_id': reference.get('id') if reference else '',
        'tags': list(shop.tags),
        'spec_text': entry.spec_text,
    }
    if shop is DANAWA:
        item['danawa_rank'] = entry.rank
    for field in _REFERENCE_FIELDS.get(kind, ()) if reference else ():
        if reference.get(field) not in (None, ''):
            item[field] = reference[field]
    _add_specifications(item, entry, kind, shop.describes_one_product)

    performance, metric = component_performance_index(item, kind)
    item['performance_index'] = round(performance, 1)
    item['performance_metric'] = metric
    item['value_per_10000krw'] = round(performance / max(1.0, entry.price / 10_000.0), 3)
    return item


def _add_specifications(item: Dict[str, Any], entry: ListedProduct, kind: str, describes_one_product: bool) -> None:
    """Add what the listing says about the part; only its own text can name its capacity."""
    everything = f'{entry.name} {entry.spec_text}'
    own_spec_text = entry.spec_text if describes_one_product else ''
    if kind == 'cpu':
        item.update({key: value for key, value in infer_cpu_metadata(everything).items() if value})
        return
    if kind == 'gpu':
        _set_if_known(item, 'vram', infer_gpu_vram(everything))
        text = normalize_text(everything)
        item.setdefault('vendor', 'AMD' if 'radeon' in text or 'amd' in text else 'NVIDIA')
        return

    item['brand'] = infer_brand(entry.name, str(item.get('brand') or ''))
    if kind == 'ram':
        item.update({**parse_ram_metadata(own_spec_text), **parse_ram_metadata(entry.name)})
    elif kind == 'mb':
        item.update(infer_mb_metadata(everything))
    elif kind == 'psu':
        _set_if_known(item, 'watt', infer_psu_watt(everything))
    elif kind in ('storage', 'hdd'):
        _set_if_known(item, 'capacity', capacity_mb_from_text(entry.name)
                      or capacity_mb_from_text(_LARGEST_OPTION.sub(' ', own_spec_text)))
        if kind == 'hdd':
            _set_if_known(item, 'rpm', infer_hdd_rpm(everything))
    elif kind == 'case':
        text = normalize_text(everything)
        _set_if_known(item, 'form_factor', 'mATX' if 'matx' in text or 'm-atx' in text else 'ATX' if 'atx' in text else '')
        _set_if_known(item, 'color', 'White' if 'white' in text or '화이트' in text
                      else 'Black' if 'black' in text or '블랙' in text else '')


def _set_if_known(item: Dict[str, Any], field: str, value: Any) -> None:
    if value:
        item[field] = value


def _price_tier(reference: Optional[Dict[str, Any]], price: int) -> str:
    known = normalize_text(reference.get('tier')) if reference else ''
    if known in ('low', 'mid', 'high'):
        return known
    return 'high' if price >= 600_000 else 'mid' if price >= 180_000 else 'low'


def performance_reference_for_danawa_product(part_type: Any, product_name: Any) -> Optional[Dict[str, Any]]:
    """Return the reference part with the same performance; a similar model number is not enough."""
    kind = normalize_browse_part_type(part_type)
    name = str(product_name or '')
    find = {'gpu': _reference_gpu, 'cpu': _reference_cpu, 'ram': _reference_ram}.get(kind)
    # Other parts are described by the shop's own specification: copying that
    # of a loosely similar motherboard or drive would be unsafe.
    return find(name, CATALOGS[kind]) if find else None


def _reference_gpu(name: str, parts: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    model = gpu_exact_model_key(name)
    if not model:
        return None
    candidates = [part for part in parts if gpu_exact_model_key(part.get('name')) == model]
    memory = infer_gpu_vram(name)
    if memory:
        candidates = [part for part in candidates if safe_int(part.get('vram'), 0) == memory]
    elif len({part.get('vram') for part in candidates}) > 1:
        return None
    return candidates[0] if candidates else None


def _cpu_models(name: Any) -> set:
    """Keep suffixes such as K, KF, F, X or X3D, also of Core Ultra's three-digit models."""
    return set(_CPU_MODEL.findall(normalize_text(name)))


def _reference_cpu(name: str, parts: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    models, vendor = _cpu_models(name), normalize_text(cpu_vendor({'name': name}))
    candidates = [part for part in parts if models & _cpu_models(part.get('name'))
                  and (not vendor or normalize_text(part.get('vendor')) == vendor)]
    return candidates[0] if len(candidates) == 1 else None


def _reference_ram(name: str, parts: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Memory performs by capacity and speed, whatever its brand."""
    wanted = parse_ram_metadata(name)
    if not all(wanted.get(field) for field in ('type', 'gb', 'speed')):
        return None
    return next((part for part in parts if all(part.get(field) == wanted[field] for field in wanted)), None)
