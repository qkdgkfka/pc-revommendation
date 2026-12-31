"""Decide whether a retail listing really is the requested component, and whether its price still counts."""
from __future__ import annotations

import re
from typing import Any, Dict
from urllib.parse import parse_qsl, quote_plus, urlsplit

from price_age import is_current, seen_at
from product_metadata import (
    DANAWA_BROWSE_DEFAULT_QUERIES,
    clean_visible_text,
    compatible_price_name,
    normalize_text,
    safe_int,
)
from retailer_parsing import (
    DANAWA_RUNTIME_GPU_REJECT_TOKENS,
    danawa_category_label_matches,
    danawa_gpu_name_rejected,
    danawa_url_category_id,
)

LOWEST_PRICE, HIGHEST_PRICE = 1_000, 20_000_000

DANAWA_CATEGORY_IDS = {
    'cpu': {'113990', '113973'}, 'gpu': {'112753'}, 'ram': {'112752'}, 'mb': {'112751'},
    'storage': {'112760'}, 'hdd': {'1131401'}, 'psu': {'112777'}, 'case': {'112775'},
}
COMPUZONE_CATEGORY_IDS = {
    'cpu': '1012', 'mb': '1013', 'ram': '1014', 'storage': '1276', 'hdd': '1015',
    'gpu': '1016', 'case': '1147', 'psu': '1148', 'software': '1011',
}
_KIND_ALIASES = {'memory': 'ram', 'ssd': 'storage', 'motherboard': 'mb', 'mainboard': 'mb'}

# Words in the names of accessories and complete devices that searches for a part also return.
_NOT_INTERNAL_STORAGE = (
    '노트북', '게이밍 pc', '데스크탑', '컴퓨터 본체', '외장', 'portable', '케이스', 'enclosure',
    '도킹', 'dock', '허브', 'hub', 'usb', 'sd카드', '메모리카드',
)
_REJECTED_WORDS = {
    'ram': ('메인보드', '메인 보드', ' cpu ', '키트', 'kit', 'h610m', 'b550', 'b650', 'b760'),
    'storage': _NOT_INTERNAL_STORAGE,
    'hdd': (*_NOT_INTERNAL_STORAGE, 'ssd', 'nvme', 'm.2', 'm2'),
    'psu': ('케이블', '연장', '변환'),
    'case': ('파우치', '가방', '보호필름', '케이블', '쿨러', '팬', '스마트폰', '태블릿'),
    'software': ('강의', '책', '도서', '스티커', '키보드', '마우스'),
}
# A "스레드리퍼" is a processor and not refurbished.
_USED_OR_MOBILE = re.compile(r'중고|(?<!스레드)리퍼|refurb|노트북|so-?dimm')
_COMPLETE_PC = ('조립pc', '본체', '데스크탑', '노트북', '브라켓')
_ACCESSORY = ('장착가이드', '브라켓', '변환', '연장', '외장', '도킹', '하드랙', '보관함', '액세서리', '악세서리')
# The shops sort these under hard disks and SSDs.
_NOT_A_DRIVE = ('케이스', 'enclosure', 'usb', '가이드', '핫스왑', 'hot-swap', '복사기', '삭제기', '파쇄기', '천공',
                '프린터', 'dzonei')
# "[ASUS] PRIME H810M-A + [INTEL] Ultra5 245K [결합할인]" costs as much as both, "(벌크 + 쿨러)" is one processor.
_BUNDLE = re.compile(r'\+\s*\[|결합\s*할인|합본|필승\s*조합|\+[^+]*(?:지포스|라데온|프로세서)')

# Prices that were calculated or taken from the reference catalogue, not seen at a shop.
_NOT_OBSERVED = frozenset({'', 'catalog', 'catalog_search', 'catalog_fallback', 'danawa_search',
                           'estimated', 'unavailable'})
_COMPUZONE_PRODUCT = re.compile(r'(?:ProductNo|productno|product_no)=\d')
_DANAWA_PRODUCT = re.compile(r'(?:^|&)pcode=\d')


def _kind(part_type: Any) -> str:
    key = normalize_text(part_type)
    return _KIND_ALIASES.get(key, key)


def _has_any(text: str, words) -> bool:
    return any(word in text for word in words)


def danawa_search_url(name: Any) -> str:
    query = quote_plus(str(name or '').strip())
    return f'https://search.danawa.com/dsearch.php?query={query}' if query else ''


def danawa_category_matches(part_type: Any, category: Any) -> bool:
    return danawa_category_label_matches(normalize_text(part_type), clean_visible_text(category).lower())


def danawa_name_rejected(part_type: Any, product_name: Any, category: Any = '') -> bool:
    name = clean_visible_text(product_name).lower()
    kind = _kind(part_type)
    if kind == 'gpu':
        return danawa_gpu_name_rejected(name, DANAWA_RUNTIME_GPU_REJECT_TOKENS)
    if clean_visible_text(category) and danawa_category_matches(part_type, category):
        return False
    return _has_any(name, _REJECTED_WORDS.get(kind, ()))


def danawa_url_category_matches(part_type: Any, url: Any) -> bool:
    kind = _kind(part_type)
    category = danawa_url_category_id(url)
    if kind == 'gpu':
        return category in DANAWA_CATEGORY_IDS['gpu']
    if kind in ('mb', 'storage', 'hdd'):
        return not category or category in DANAWA_CATEGORY_IDS[kind]
    return True


def danawa_url_rejected(part_type: Any, url: Any) -> bool:
    """A graphics card link must not lead through an advertisement to another shop."""
    raw = str(url or '').lower()
    return _kind(part_type) == 'gpu' and ('/bridge/' in raw or 'go_link_goods' in raw)


def market_component_name_valid(part_type: str, name: str) -> bool:
    """Reject used goods, complete computers and accessories."""
    lower = normalize_text(name)
    if _USED_OR_MOBILE.search(lower):
        return False
    if part_type == 'cpu':
        return not _has_any(lower, _COMPLETE_PC)
    if part_type in ('ram', 'storage', 'hdd', 'psu', 'case') and _has_any(lower, _ACCESSORY):
        return False
    if part_type in ('storage', 'hdd') and _has_any(lower, _NOT_A_DRIVE):
        return False
    return not danawa_name_rejected(part_type, name, DANAWA_BROWSE_DEFAULT_QUERIES.get(part_type, ''))


def market_product_url(url: Any) -> bool:
    """Whether a link shows one exact product of a supported retailer."""
    try:
        parsed = urlsplit(str(url or ''))
        host = (parsed.hostname or '').lower()
    except ValueError:
        return False
    if parsed.scheme not in ('http', 'https'):
        return False
    if host == 'prod.danawa.com':
        return bool(_DANAWA_PRODUCT.search(parsed.query))
    return ((host == 'compuzone.co.kr' or host.endswith('.compuzone.co.kr'))
            and bool(_COMPUZONE_PRODUCT.search(parsed.query)))


def retail_quote_valid(part_type: str, query: str, item: Dict[str, Any]) -> bool:
    """Validate an observed listing without comparing its price to an old estimate."""
    name = item.get('product_name') or item.get('name') or ''
    url = item.get('url') or ''
    if not (LOWEST_PRICE <= safe_int(item.get('price'), 0) <= HIGHEST_PRICE
            and not _BUNDLE.search(name)
            and market_product_url(url)
            and market_component_name_valid(part_type, name)
            and compatible_price_name(query, name)):
        return False
    parsed = urlsplit(url)
    if 'compuzone' in (parsed.hostname or ''):
        category = dict(parse_qsl(parsed.query)).get('MediumDivNo')
        return not category or category == COMPUZONE_CATEGORY_IDS.get(part_type)
    return danawa_url_category_matches(part_type, url) and not danawa_url_rejected(part_type, url)


def verified_price_info(part: Dict[str, Any]) -> bool:
    """Whether a shop was seen offering this exact product at this price within the last day."""
    return (
        safe_int(part.get('price'), 0) > 0
        and not part.get('stale')
        and normalize_text(part.get('price_source')) not in _NOT_OBSERVED
        and market_product_url(part.get('url'))
        and is_current(seen_at(part))
    )
