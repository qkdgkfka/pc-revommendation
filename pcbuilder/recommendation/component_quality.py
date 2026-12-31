"""RAM/SSD purchasing preferences, separate from measured gaming performance.

Recognition is a transparent preference, not a reliability certification.
Only reported specifications earn specification points; missing data stays unknown.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, Hashable, List

from ..products.product_specs import normalize_specs, number

Part = Dict[str, Any]

_BRANDS = {
    'samsung': r'samsung\b|삼성전자|삼성(?=\s|\])',
    'klevv': r'(?:(?:essencore|에센코어)\s+)?(?:klevv\b|클레브)',
    'sk_hynix': r'sk\s*(?:hynix\b|하이닉스)',
    'crucial': r'micron\b|crucial\b|마이크론|크루셜',
    'kingston': r'kingston\b|킹스톤',
    'gskill': r'g[. ]?skill\b|지스킬',
    'corsair': r'corsair\b|커세어',
    'teamgroup': r'team\s*group\b|팀그룹',
    'adata': r'adata\b|xpg\b|에이데이타',
    'wd': r'western\s+digital\b|wd\b|웨스턴디지털',
    'solidigm': r'solidigm\b|솔리다임',
    'kioxia': r'kioxia\b|키오시아',
    'seagate': r'seagate\b|씨게이트',
    'sandisk': r'sandisk\b|샌디스크',
    'lexar': r'lexar\b|렉사',
    'transcend': r'transcend\b|트랜센드',
    'patriot': r'patriot\b|패트리어트',
}
_ONLY_DRIVES = {'wd', 'solidigm', 'kioxia', 'seagate', 'sandisk'}
_ONLY_MEMORY = {'gskill'}
_BRAND_PATTERNS = {
    kind: {brand: re.compile(pattern, re.I) for brand, pattern in _BRANDS.items() if brand not in unrelated}
    for kind, unrelated in (('ram', _ONLY_DRIVES), ('storage', _ONLY_MEMORY))
}
_PRICE_PREMIUM = 1.35


def recognized_brand(part: Part, kind: str) -> str:
    # Retail title wins over inherited reference metadata. "Other Samsung IC"
    # does not make an unknown module a Samsung product.
    name = str(part.get('product_name') or part.get('name')
               or part.get('brand') or part.get('manufacturer') or '').strip()
    name = re.sub(r'^\[([^\]]+)\]\s*', r'\1 ', name)
    return next((brand for brand, pattern in _BRAND_PATTERNS[kind].items() if pattern.match(name)), '')


def is_nvme(part: Part) -> bool:
    fields = ['product_name', 'interface', 'protocol', 'spec_text']
    if not part.get('product_name'):
        fields.append('name')
    text = ' '.join(str(part.get(field) or '') for field in fields)
    return bool(re.search(r'\bnvme\b', text, re.I)) and not re.search(r'\bsata\b', text, re.I)


def component_quality(part: Part, kind: str) -> float:
    """Rate memory or a drive from 0 to 1 by its maker and its specifications."""
    known = bool(recognized_brand(part, kind))
    return (_memory_quality if kind == 'ram' else _drive_quality)(part, normalize_specs(part, kind), known)


def _memory_quality(part: Part, specs: Dict[str, Any], known: bool) -> float:
    speed, latency = _amount(specs.get('speed')), _amount(specs.get('cl'))
    generation = str(part.get('type') or specs.get('memory_type') or '').upper()
    # Beyond these mainstream transfer rates no speculative gaming gain.
    target = 6000 if 'DDR5' in generation else 3600
    nanoseconds = 2000 * latency / speed if latency and speed else 0
    latency_bonus = 0.15 * min(1.0, 10 / nanoseconds) if nanoseconds else 0
    return 0.55 * known + 0.30 * min(1.0, speed / target) + latency_bonus


def _drive_quality(part: Part, specs: Dict[str, Any], known: bool) -> float:
    nand = str(part.get('nand') or specs.get('nand') or '').upper()
    dram = str(part.get('dram') or specs.get('dram') or '').lower()
    return (0.50 * known + 0.15 * is_nvme(part)
            + 0.15 * min(1.0, _amount(specs.get('read_speed')) / 7000)
            + 0.08 * min(1.0, _amount(specs.get('write_speed')) / 6000)
            + 0.08 * (nand in {'TLC', 'MLC', 'SLC'})
            + 0.04 * (dram in {'yes', 'true'}))


def _amount(value: Any) -> float:
    return max(0.0, number(value))


def quality_value_scores(parts: List[Part], kind: str, price_for: Callable[[Part], int]) -> List[float]:
    """Allow a modest quality premium while keeping affordable fallbacks.

    Compare like capacities (and RAM generation), not a small stick/SSD with a
    larger kit/drive. Above a 35% premium the price penalty grows; brand alone
    cannot justify several times the equivalent product's price. Budget and
    compatibility remain hard constraints in the build search.
    """
    def comparable(part: Part) -> Hashable:
        if kind == 'ram':
            return str(part.get('type') or '').upper(), _amount(part.get('gb'))
        return _amount(part.get('capacity'))

    offers = [(part, comparable(part), max(1, price_for(part))) for part in parts]
    cheapest: Dict[Hashable, int] = {}
    for _, group, price in offers:
        cheapest[group] = min(price, cheapest.get(group, price))
    return [component_quality(part, kind) - max(0.0, price / cheapest[group] - _PRICE_PREMIUM)
            for part, group, price in offers]
