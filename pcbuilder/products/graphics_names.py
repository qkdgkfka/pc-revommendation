"""What the name of a graphics card tells: who made the card and its chip, the exact model and its generation."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from .product_parsing import canonical_name, clean_visible_text, normalize_text, strip_html

GPU_MAKER_ALIASES: Dict[str, Tuple[str, ...]] = {
    'msi': ('msi', '엠에스아이'),
    'gigabyte': ('gigabyte', '기가바이트'),
    'palit': ('palit', '팰릿', '팔릿'),
    'colorful': ('colorful', '컬러풀'),
    'asus': ('asus', '에이수스', '아수스'),
    'zotac': ('zotac', '조텍'),
    'galax': ('galax', '갤럭시'),
    'emtek': ('emtek', '이엠텍'),
    'inno3d': ('inno3d', '이노3d', '이노쓰리디'),
    'gainward': ('gainward', '게인워드'),
    'sapphire': ('sapphire', '사파이어'),
    'powercolor': ('powercolor', '파워컬러'),
    'xfx': ('xfx',),
    'asrock': ('asrock', '애즈락'),
    'biostar': ('biostar', '바이오스타'),
    'manli': ('manli', '만리'),
}
GPU_MAKER_LABELS: Dict[str, str] = {
    'msi': 'MSI',
    'gigabyte': 'Gigabyte',
    'palit': 'Palit',
    'colorful': 'Colorful',
    'asus': 'ASUS',
    'zotac': 'ZOTAC',
    'galax': 'GALAX',
    'emtek': 'Emtek',
    'inno3d': 'INNO3D',
    'gainward': 'Gainward',
    'sapphire': 'Sapphire',
    'powercolor': 'PowerColor',
    'xfx': 'XFX',
    'asrock': 'ASRock',
}
_NO_MAKER = {'any', 'all', 'none', 'nopref', '무관', '선호없음'}

# What gives away the chip of a graphics card, in either alphabet.
_CHIP_WORDS = (
    ('AMD', re.compile(r'radeon|라데온|\brx\s?\d{3,4}|\bamd\b')),
    ('Intel', re.compile(r'\barc\b|\bintel\b|인텔')),
    ('NVIDIA', re.compile(r'geforce|지포스|nvidia|엔비디아|quadro|쿼드로|\brtx\b|\b[rg]tx?\s?\d{3,4}')),
)
_MODEL = re.compile(r'\b(rtx|gtx|rx)\s*([0-9]{3,5})\s*(ti\s*super|super|ti|xtx|xt|gre)?\b', re.I)
_CHIPSET = re.compile(r'\b(RTX|GTX|RX)\s*[- ]?\s*(\d{4})\s*(Ti\s*Super|Ti|Super|XTX|XT|GRE)?\b', re.I)
_ARC_MODEL = re.compile(r'\barc\s*([ab])\s*(\d{3})\b', re.I)  # "Arc Pro B70" is a card for workstations.
_MODIFIERS = {'tisuper': 'Ti Super', 'super': 'Super', 'ti': 'Ti', 'xtx': 'XTX', 'xt': 'XT', 'gre': 'GRE'}

# Numbers that name another model when they appear beside the one that was asked for.
_MODEL_NUMBERS = (
    '1050', '1060', '1070', '1080', '1650', '1660',
    '2060', '2070', '2080', '3050', '3060', '3070', '3080', '3090',
    '4060', '4070', '4080', '4090', '5050', '5060', '5070', '5080', '5090',
    '5500', '5600', '5700', '6400', '6500', '6600', '6650', '6700', '6750',
    '6800', '6900', '6950', '7600', '7700', '7800', '7900', '8600', '8700', '8800',
)


def gpu_maker_normalize(value: Any) -> str:
    """Return the maker named first; its distributor may follow: "SAPPHIRE RX 9070 XT 이엠텍"."""
    text = re.sub(r'[^0-9a-z가-힣]+', '', normalize_text(strip_html(str(value or ''))))
    named = [(text.index(alias), key) for key, aliases in GPU_MAKER_ALIASES.items()
             for alias in aliases if alias in text]
    return min(named)[1] if named else ''


def gpu_maker_label(key: str) -> str:
    return GPU_MAKER_LABELS.get(key, key.upper())


def normalize_gpu_maker_prefs(value: Any) -> List[str]:
    """Return the makers that a request names, each once, however it lists them."""
    if value is None:
        return []
    names = re.split(r'[,/ ]+', value) if isinstance(value, str) else value if isinstance(value, list) else [value]
    makers = (gpu_maker_normalize(name) or normalize_text(name) for name in map(str, names) if name.strip())
    return list(dict.fromkeys(maker for maker in makers if maker and maker not in _NO_MAKER))


def gpu_vendor(name: Any, spec_text: Any = '') -> str:
    """Return who made the chip, not the card. What the name says counts before the specification."""
    for text in (normalize_text(name), normalize_text(spec_text)):
        for vendor, words in _CHIP_WORDS:
            if words.search(text):
                return vendor
    return ''


def vendor_normalize(value: Any) -> str:
    """Return the chip maker that a request asks for, or 'ANY'."""
    text = normalize_text(value)
    if 'nvidia' in text or 'geforce' in text:
        return 'NVIDIA'
    return 'AMD' if 'amd' in text or 'radeon' in text else 'ANY'


def gpu_exact_model_key(value: Any) -> str:
    """Return the chip in one word, such as "rtx4070tisuper", or '' if the name has none."""
    name = canonical_name(value).replace('-', ' ')
    model = _MODEL.search(name)
    if model:
        return f'{model[1].lower()}{model[2]}{_modifier_key(model[3])}'
    arc = _ARC_MODEL.search(name)
    return f'arc{arc[1].lower()}{arc[2]}' if arc else ''


def _modifier_key(modifier: Any) -> str:
    return re.sub(r'\s+', '', (modifier or '').lower())


def query_model_name(query: Any) -> str:
    """Return the chip of a wanted card as shops write it, or the query without its maker.

    Danawa's results are more reliable for the chip alone than with marketing
    words such as "NVIDIA GeForce" or "AMD Radeon" before it.
    """
    text = clean_visible_text(query)
    maker = gpu_maker_normalize(text)
    if maker:
        for alias in GPU_MAKER_ALIASES[maker]:
            text = re.sub(rf'\b{re.escape(alias)}\b', ' ', text, flags=re.I)
        text = re.sub(r'\s+', ' ', text).strip()
    model = gpu_exact_model_key(text)
    if model.startswith('arc'):
        return f'Arc {model[3:].upper()}'
    if not model:
        return text
    family, number, modifier = re.fullmatch(r'([a-z]+)(\d+)([a-z]*)', model).groups()
    memory = re.search(r'\b(8|12|16|20|24|32)\s*gb\b', clean_visible_text(query), re.I)
    return ' '.join(filter(None, (family.upper(), number, _MODIFIERS.get(modifier), memory and f'{memory[1]}GB')))


def gpu_series_key(value: Any) -> str:
    """Generation labels are distinct from exact chipsets (RX 9000 != RX 9070)."""
    text = str(value or '')
    match = re.fullmatch(r'\s*(RTX|GTX|RX)\s*[- ]?\s*(\d{2}|\d000)(?:\s+series)?\s*', text, re.I)
    if match:
        family, generation = match[1].upper(), match[2]
        return f'{family} {generation}' if (family == 'RX') == (len(generation) == 4) else ''
    arc = re.fullmatch(r'\s*Arc\s*([AB])(?:\s+series)?\s*', text, re.I)
    return f'Arc {arc[1].upper()}' if arc else ''


def gpu_search_metadata(item: Dict[str, Any]) -> Dict[str, str]:
    """Prefer structured chipset data; parse a retail title only at ingestion."""
    names = [str(item.get(field) or '') for field in ('chipset', 'gpu_model', 'model', 'product_name', 'name')]
    maker = gpu_maker_normalize(item.get('manufacturer')) or gpu_maker_normalize(item.get('product_name') or item.get('name'))
    match = next(filter(None, map(_CHIPSET.search, names)), None)
    if not match:
        arc = next(filter(None, map(_ARC_MODEL.search, names)), None)
        if not arc:
            return {}
        line = arc[1].upper()
        return {'vendor': 'Intel', 'family': 'Intel Arc', 'series': f'Arc {line}', 'chipset': f'Arc {line}{arc[2]}',
                'manufacturer': maker}
    family, number, modifier = match[1].upper(), match[2], _MODIFIERS.get(_modifier_key(match[3]))
    # An RTX 4000 or 6000 is a card for workstations.
    gaming = family != 'RTX' or int(number[2]) >= 5
    generation = number[0] + '000' if family == 'RX' else number[:2]
    return {
        'vendor': 'AMD' if family == 'RX' else 'NVIDIA',
        'family': 'Radeon RX' if family == 'RX' else f'GeForce {family}' if gaming else 'RTX workstation',
        'series': (gpu_series_key(item.get('series')) or f'{family} {generation}') if gaming else '',
        'chipset': f'{family} {number}' + (f' {modifier}' if modifier else ''),
        'manufacturer': maker,
    }


def compatible_gpu_price_name(catalog_name: Any, price_name: Any) -> bool:
    """Whether a product of a shop has exactly the chip, and the memory, of the card in the catalogue."""
    wanted, listed = canonical_name(catalog_name), canonical_name(price_name)
    model = gpu_exact_model_key(catalog_name)
    if not model:
        return True
    if model != gpu_exact_model_key(price_name) or _is_mobile(wanted) != _is_mobile(listed):
        return False
    memory, offered = (re.search(r'\b(\d+)\s*gb\b', name) for name in (wanted, listed))
    if memory and (not offered or memory[1] != offered[1]):
        return False
    number = re.search(r'\d{3,5}', model)
    return not any(other != (number and number[0]) and re.search(rf'(?<!\d){other}(?!\d)', listed) for other in _MODEL_NUMBERS)


def _is_mobile(name: str) -> bool:
    return bool(re.search(r'\b(?:rtx|gtx|rx)\s*\d{3,5}\s*m\b', name))
