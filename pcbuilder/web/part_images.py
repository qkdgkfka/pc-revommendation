"""Find and deliver the photograph that belongs to one component."""
from __future__ import annotations

import re
from html import escape
from http.server import BaseHTTPRequestHandler
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Set, Tuple
from urllib.parse import urlparse

from .. import runtime as state
from ..products.name_matching import compatible_price_name, image_name_tokens
from ..products.product_images import (
    fetch_product_image,
    fetch_product_page_image,
    image_source_priority,
    retailer_image_url,
)
from ..products.product_metadata import normalize_browse_part_type
from ..products.product_pages import product_page_key
from ..products.product_parsing import canonical_name, clean_visible_text, normalize_text
from ..shops import retail
from ..shops.market_catalog import from_saved_products
from ..shops.quote_rules import market_component_name_valid
from .transport import send_bytes, send_security_headers

MAX_CANDIDATES = 3
MAX_NAME_LENGTH = 300
# After six hours a browser may still show its copy while it asks for a new one.
_PHOTO_CACHE_CONTROL = 'public, max-age=21600, stale-while-revalidate=604800'
_STORAGE_VARIANTS = {'pro', 'evo', 'plus'}
_CAPACITY_TOKEN = re.compile(r'\d+(?:gb|tb|w)|kit\d+x\d+')
_IMAGE_FILE = re.compile(r'\.(?:jpe?g|png|gif|webp|avif)$', re.I)
_PLACEHOLDER = """<svg xmlns="http://www.w3.org/2000/svg" width="320" height="240" viewBox="0 0 320 240">
<rect width="320" height="240" rx="24" fill="#eef4ff"/>
<rect x="68" y="50" width="184" height="112" rx="18" fill="#d9e6ff"/>
<rect x="92" y="78" width="136" height="18" rx="9" fill="#0052cc" opacity=".36"/>
<rect x="104" y="110" width="112" height="14" rx="7" fill="#0052cc" opacity=".24"/>
<text x="160" y="191" text-anchor="middle" font-family="system-ui, sans-serif" font-size="14" font-weight="700" fill="#0052cc">{label}</text>
<text x="160" y="218" text-anchor="middle" font-family="system-ui, sans-serif" font-size="13" fill="#526580">대표 이미지 없음</text>
</svg>"""


class _SavedPhotos(NamedTuple):
    """The photos of the saved products of one part type, by what identifies a product."""
    by_sales_page: Dict[Any, Set[str]]
    by_name: Dict[str, Set[str]]
    listings: List[Tuple[str, Set[str], str]]  # Name, its tokens, and the photo.


@from_saved_products
def _saved_photos(kind: str, rows: Iterable[Dict[str, Any]]) -> _SavedPhotos:
    photos = _SavedPhotos({}, {}, [])
    for row in rows:
        url = retailer_image_url(row.get('image_url'))
        name = row.get('product_name') or row.get('name') or ''
        # A search for memory also finds modules for notebooks.
        if not url or kind == 'ram' and not market_component_name_valid(kind, name):
            continue
        photos.by_sales_page.setdefault(product_page_key(row.get('url')), set()).add(url)
        photos.by_name.setdefault(canonical_name(name), set()).add(url)
        photos.listings.append((name, image_name_tokens(name, kind), url))
    return photos


def _by_source(url: str) -> Tuple[int, str]:
    return image_source_priority(url), url


def _capacities(tokens) -> set:
    return {token for token in tokens if _CAPACITY_TOKEN.fullmatch(token)}


def _same_model(name: Any, requested: Set[str], listed_name: str, listed: Set[str], kind: str) -> bool:
    """Match a reference name to a listing without borrowing a sibling model's photo."""
    if not requested.issubset(listed):
        return False
    if kind in {'gpu', 'ram'} and not compatible_price_name(name, listed_name):
        return False
    if kind == 'storage' and requested & _STORAGE_VARIANTS != listed & _STORAGE_VARIANTS:
        return False
    # Capacity tokens must agree even when the retailer appends distributor
    # or package descriptions.
    return _capacities(requested) == _capacities(listed)


def saved_part_image_urls(name: Any, part_type: Any, product_url: str = '') -> List[str]:
    """Return the photos of the product on this sales page, or else of this name, the best source first."""
    kind = normalize_browse_part_type(part_type)
    photos = _saved_photos(kind)
    sales_page = product_page_key(product_url)
    if sales_page:
        urls = photos.by_sales_page.get(sales_page, ())
    else:
        urls = photos.by_name.get(canonical_name(name)) or _photos_of_model(name, kind, photos)
    return sorted(urls, key=_by_source)


def _photos_of_model(name: Any, kind: str, photos: _SavedPhotos) -> Set[str]:
    requested = image_name_tokens(name, kind)
    if not any(re.search(r'\d', token) for token in requested):
        return set()  # Without a model number a name fits too many products.
    return {url for listed_name, listed, url in photos.listings
            if _same_model(name, requested, listed_name, listed, kind)}


def _cache_key(name: Any, part_type: Any, product_url: str) -> Any:
    return product_page_key(product_url) or (normalize_text(part_type), canonical_name(clean_visible_text(name)))


def resolve_part_image_url(name: Any, part_type: Any = '', product_url: str = '', excluded=()) -> str:
    clean_name = clean_visible_text(name)
    if not clean_name:
        return ''
    key = _cache_key(name, part_type, product_url)
    candidates = set(saved_part_image_urls(clean_name, part_type, product_url))
    candidates.add(state.IMAGE_URL_CACHE.get(key) or '')
    for url in sorted(candidates - {''}, key=_by_source):
        if url not in excluded:
            state.IMAGE_URL_CACHE[key] = url
            return url
    # A known SKU is recovered from its own sales page in find_part_photo.
    # Do not replace it with another product returned by a price search.
    if product_page_key(product_url) or excluded:
        return ''
    try:
        live = retail.fetch_market_top_product(clean_name, part_type, timeout=3.0)
        image_url = retailer_image_url((live or {}).get('image_url'))
    except Exception:
        return ''
    if image_url:
        state.IMAGE_URL_CACHE[key] = image_url
    return image_url


class _PhotoSearch:
    """Fetch candidates once each and remember the first one a browser could retry."""

    def __init__(self):
        self.tried = set()
        self.retry_url = ''

    def fetch(self, url: str):
        if not url or url in self.tried:
            return None
        self.tried.add(url)
        photo = fetch_product_image(url)
        if not photo:
            self.retry_url = self.retry_url or url
        return photo


def find_part_photo(name: str, part_type: str, product_url: str = '',
                    supplied_url: str = '') -> Tuple[Optional[Tuple[bytes, str]], str]:
    """Return (photo, retry URL): saved photos, then a price search, then the sales page."""
    search = _PhotoSearch()
    candidates = {*saved_part_image_urls(name, part_type, product_url), supplied_url} - {''}
    for url in sorted(candidates, key=_by_source)[:MAX_CANDIDATES]:
        photo = search.fetch(url)
        if photo:
            return photo, ''
    photo = search.fetch(resolve_part_image_url(name, part_type, product_url, search.tried))
    if not photo and product_page_key(product_url):
        recovered_url = fetch_product_page_image(product_url)
        photo = search.fetch(recovered_url)
        if photo:
            state.IMAGE_URL_CACHE[_cache_key(name, part_type, product_url)] = recovered_url
    return (photo, '') if photo else (None, search.retry_url)


def placeholder_svg(name: Any) -> bytes:
    label = escape(clean_visible_text(name)[:28] or 'PC Part')
    return _PLACEHOLDER.format(label=label).encode('utf-8')


def _supplied_photo_url(params: Dict[str, str]) -> str:
    """The client's photo hint, unless it is really a product page."""
    url = retailer_image_url(params.get('image_url'))
    if not url or product_page_key(url) or url == retailer_image_url(params.get('product_url')):
        return ''
    return url


def send_part_image(handler: BaseHTTPRequestHandler, params: Dict[str, str]) -> None:
    name = (params.get('name') or '')[:MAX_NAME_LENGTH]
    photo, retry_url = find_part_photo(
        name, params.get('type') or '', params.get('product_url') or '', _supplied_photo_url(params))
    if photo:
        send_bytes(handler, 200, *photo, cache_control=_PHOTO_CACHE_CONTROL)
    elif _IMAGE_FILE.search(urlparse(retry_url).path):
        _redirect_to_photo(handler, retry_url)
    else:
        send_bytes(handler, 200, placeholder_svg(name), 'image/svg+xml; charset=utf-8')


def _redirect_to_photo(handler: BaseHTTPRequestHandler, url: str) -> None:
    """Let the browser retry an allowlisted retailer photo this server could not load."""
    handler.send_response(302)
    handler.send_header('Location', url)
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('Content-Length', '0')
    send_security_headers(handler)
    handler.end_headers()
