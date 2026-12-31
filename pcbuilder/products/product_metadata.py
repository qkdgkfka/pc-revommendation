"""What the name and description of a product tell about it: its kind, size, speed, socket, output and brand.

RAM's `type` is its DDR generation; `component_type` identifies the component.
"""
from __future__ import annotations

import re
from typing import Any, Dict

from ..catalogs.hardware_facts import CHIPSETS, chipset_in, processor_in, processor_socket
from ..common.numbers import safe_int
from .product_parsing import clean_visible_text, normalize_text

DANAWA_BROWSE_DEFAULT_QUERIES = {
    'cpu': 'CPU',
    'gpu': '그래픽카드',
    'ram': 'RAM 메모리',
    'mb': '메인보드',
    'storage': 'SSD',
    'hdd': 'HDD',
    'psu': '파워서플라이',
    'case': 'PC 케이스',
    'software': 'Windows 소프트웨어',
}
_PART_TYPE_ALIASES = {
    'memory': 'ram', 'ssd': 'storage', 'motherboard': 'mb', 'mainboard': 'mb',
    'power': 'psu', 'chassis': 'case',
}


def part_kind(value: Any) -> str:
    """Return the short name of a kind of part, such as 'ram' for 'memory'."""
    name = normalize_text(value)
    return _PART_TYPE_ALIASES.get(name, name)


def normalize_browse_part_type(value: Any) -> str:
    """Return the kind of part that a request means, or '' for an unknown one."""
    kind = part_kind(value)
    return kind if kind in DANAWA_BROWSE_DEFAULT_QUERIES else ''


def parse_ram_metadata(text: Any) -> Dict[str, Any]:
    """Return the generation, the capacity of the whole kit and the speed, as far as the text has them."""
    lower = clean_visible_text(text).lower()
    result: Dict[str, Any] = {}
    generation = re.search(r'\bddr\s*([45])\b', lower)
    if generation:
        result['type'] = f'DDR{generation[1]}'
    sizes = [safe_int(size) for size in re.findall(r'\b(\d{1,3})\s*gb\b', lower)]
    kits = [safe_int(size) * safe_int(count) for size, count in re.findall(r'\b(\d{1,3})\s*gb\s*[x×*]\s*(\d+)\b', lower)]
    capacity = max((size for size in sizes + kits if 4 <= size <= 512), default=0)
    if capacity:
        result['gb'] = capacity
    stated = (re.search(r'\bddr\s*[45]\s*[- ]?(\d{4,5})\b', lower)
              or re.search(r'\b(\d{4,5})\s*(?:mhz|mt/s|mts)\b', lower))
    speed = safe_int(stated[1]) if stated else 0
    if 1600 <= speed <= 10000:
        result['speed'] = speed
    return result


def capacity_mb_from_text(text: Any) -> int:
    """Return the largest capacity that the text names, where 1TB counts as 1000."""
    lower = clean_visible_text(text).lower()
    values = [int(float(value) * 1000) for value in re.findall(r'\b(\d{1,300}(?:\.\d+)?)\s*tb\b', lower)]
    values += [safe_int(value) for value in re.findall(r'\b(\d{2,6})\s*gb\b', lower)]
    return max((value for value in values if 32 <= value <= 100_000), default=0)


def infer_cpu_metadata(text: Any) -> Dict[str, Any]:
    """Return the vendor and, where the model number settles it, the socket of a processor."""
    name = normalize_text(text)
    model = processor_in(text)
    if model:
        vendor = model.vendor
    elif re.search(r'ryzen|라이젠|amd|threadripper|스레드리퍼|epyc', name):
        vendor = 'AMD'
    else:
        vendor = 'Intel' if re.search(r'intel|인텔|core|ultra|xeon|제온', name) else ''
    result: Dict[str, Any] = {'vendor': vendor} if vendor else {}
    socket = processor_socket(model)
    if socket:
        result['socket'] = socket
    return result


_MEMORY_GENERATION = re.compile(r'(?<![a-z0-9])d(?:dr)?\s?([345])(?![0-9a-z])')


def infer_mb_metadata(name: Any, spec_text: Any = '') -> Dict[str, Any]:
    """Return the socket that the chipset belongs to and the memory, unless a board could be for either kind."""
    chipset = CHIPSETS.get(chipset_in(name) or chipset_in(spec_text))
    if chipset is None:
        return {}
    result: Dict[str, Any] = {'socket': chipset.socket}
    if len(chipset.memory) == 1:
        result['ram_type'] = chipset.memory[0]
        return result
    for text in (name, spec_text):
        stated = {f'DDR{generation}' for generation in _MEMORY_GENERATION.findall(normalize_text(text))}
        if len(stated) == 1:
            result['ram_type'] = stated.pop()
            break
    return result


def infer_gpu_vram(text: Any) -> int:
    sizes = (safe_int(size) for size in re.findall(r'\b(\d{1,2})\s*gb\b', clean_visible_text(text), re.I))
    return max((size for size in sizes if 4 <= size <= 64), default=0)


_WATT_RANGE = re.compile(r'\d{2,4}\s*w?\s*[~∼～\-–]\s*\d{3,4}\s*w\b', re.I)
_RATED_WATT = re.compile(r'(?:정격\s*(?:출력|파워)?|rated\s*(?:power|output)?)\s*[:：]?\s*(\d{3,4})\s*w\b', re.I)
_PLAIN_WATT = re.compile(r'(?<![\d.,~∼～\-–])(\d{3,4})\s*w(?![a-z0-9])', re.I)


def infer_psu_watt(name: Any, spec_text: Any = '') -> int:
    """Return the rated output of a power supply.

    The name belongs to the product itself. Its specification also has filter
    ranges such as 800~899W, and texts about other sizes further down: of the
    plain values only the first one is that of the product.
    """
    title, spec = (_WATT_RANGE.sub(' ', clean_visible_text(text)) for text in (name, spec_text))
    for stated in (_PLAIN_WATT.findall(title), _RATED_WATT.findall(spec)[:1], _PLAIN_WATT.findall(spec)[:1]):
        outputs = [watt for watt in map(safe_int, stated) if 150 <= watt <= 3000]
        if outputs:
            return min(outputs)
    return 0


def infer_hdd_rpm(text: Any) -> int:
    match = re.search(r'\b(5400|5900|7200)\s*(?:rpm)?\b', clean_visible_text(text), re.I)
    return safe_int(match[1]) if match else 0


_KNOWN_BRANDS = (
    'ASUS', 'ASRock', 'AMD', 'Antec', 'Corsair', 'Crucial', 'ESSENCORE', 'FSP',
    'GIGABYTE', 'G.SKILL', 'Intel', 'Kingston', 'KLEVV', 'Lian Li', 'Lexar', 'MSI',
    'NVIDIA', 'NZXT', 'PALIT', 'Samsung', 'Seagate', 'Seasonic', 'SK hynix',
    'Toshiba', 'Western Digital', 'WD', 'ZOTAC', '마이크로닉스', '이엠텍', '제이씨현',
)


def infer_brand(text: Any, fallback: str = '') -> str:
    """Return the known brand that a name contains, else its first word."""
    name = clean_visible_text(text)
    if not name:
        return fallback
    lower = name.lower()
    return next((brand for brand in _KNOWN_BRANDS if brand.lower() in lower), name.split()[0])
