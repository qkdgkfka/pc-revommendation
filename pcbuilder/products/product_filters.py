"""Filters and facets over canonical product specifications."""
from __future__ import annotations

from collections import Counter
from typing import Any, Dict, Iterable, List, Optional

from .graphics_names import gpu_search_metadata, gpu_series_key
from .product_specs import normalize_specs, number

MAX_FILTER_VALUES = 20
MAX_FILTER_LENGTH = 80
# Specifications offered as filters for each part type, in display order.
FIELDS = {
    'cpu': [
        ('platform', 'CPU 제조사'), ('cpu_family', '제품군'), ('generation', '세대'), ('socket', 'CPU 소켓'),
        ('memory_type', '지원 메모리'), ('cores', '코어 수'), ('threads', '스레드 수'),
    ],
    'mb': [
        ('manufacturer', '제조사'), ('platform', 'CPU 플랫폼'), ('socket', 'CPU 소켓'), ('chipset', '칩셋'),
        ('memory_type', '메모리 규격'), ('form_factor', '보드 크기'), ('pcie_x16', '그래픽카드 슬롯'),
    ],
    'ram': [
        ('manufacturer', '제조사'), ('usage', '사용 대상'), ('memory_type', '메모리 규격'), ('capacity_gb', '총 용량'),
        ('kit', '메모리 구성'), ('speed', '동작 속도'), ('cl', 'CAS 지연'), ('voltage', '전압'), ('color', '색상'),
        ('led', 'LED / RGB'),
    ],
    'gpu': [
        ('gpu_vendor', 'GPU 칩 제조사'), ('series', 'GPU 시리즈'), ('chipset', 'GPU 칩셋'),
        ('manufacturer', '그래픽카드 브랜드'), ('vram_gb', 'VRAM'),
    ],
    'storage': [
        ('manufacturer', '제조사'), ('form_factor', '크기 / 형태'), ('interface', '인터페이스'), ('protocol', '프로토콜'),
        ('capacity_gb', '용량'), ('nand', 'NAND 유형'), ('nand_structure', 'NAND 구조'), ('dram', 'DRAM 캐시'),
        ('read_range', '순차 읽기 (MB/s)'), ('write_range', '순차 쓰기 (MB/s)'),
    ],
    'psu': [
        ('manufacturer', '제조사'), ('form_factor', '파워 규격'), ('watt_range', '정격 출력'),
        ('rating', '80 PLUS 인증'), ('modular', '케이블 연결'), ('atx_version', 'ATX 버전'),
        ('connector', 'GPU 전원 단자'),
    ],
    'hdd': [
        ('manufacturer', '제조사'), ('usage', '사용 용도'), ('form_factor', '크기'), ('capacity_gb', '용량'),
        ('interface', '인터페이스'), ('rpm', '회전수'), ('cache_mb', '캐시'),
    ],
    'case': [('manufacturer', '제조사'), ('boards', '지원 메인보드'), ('size', '크기'), ('color', '색상')],
    'software': [('manufacturer', '제조사'), ('license', '라이선스')],
}
LABELS = {
    'Intel': 'Intel CPU용', 'AMD': 'AMD CPU용', 'Desktop': '데스크톱', 'Laptop': '노트북', 'Server': '서버',
    'NAS': 'NAS', 'Surveillance': '감시·녹화', 'Enterprise': '기업용', 'Full': '풀모듈러', 'Semi': '세미모듈러',
    'Fixed': '고정 케이블', 'yes': '포함', 'no': '없음', 'White': '화이트', 'Black': '블랙', 'Silver': '실버',
    'Red': '레드', '2.5-inch': '2.5인치', '3.5-inch': '3.5인치', 'AIC': 'PCIe 카드',
}
_VALUE_TEMPLATES = {
    'manufacturer': '{}', 'gpu_vendor': '{}', 'rating': '{}', 'speed': '{}MT/s', 'cl': 'CL{}', 'voltage': '{}V', 'rpm': '{} RPM',
    'cache_mb': '{}MB', 'cores': '{}코어', 'threads': '{}스레드',
}
# Common choices come first; everything else follows by number of products. The interface
# shows the first few of them, and puts numbers in their order.
_BOARD_SIZES = ['E-ATX', 'ATX', 'M-ATX', 'Mini-ITX']
_PREFERRED_VALUES = {
    'cpu_family': ['Core Ultra', 'Core i5', 'Core i7', 'Core i9', 'Ryzen 5', 'Ryzen 7', 'Ryzen 9'],
    'generation': ['Intel 14', 'Intel 13', 'Intel 12', 'Ryzen 9000', 'Ryzen 8000', 'Ryzen 7000', 'Ryzen 5000'],
    'cores': ['6', '8', '12', '14', '16', '24'],
    'threads': ['12', '16', '20', '24', '28', '32'],
    'speed': ['6000', '5600', '6400', '7200', '3600', '3200'],
    'manufacturer': ['Samsung', 'SK hynix', 'Western Digital', 'Micron', 'Seagate'],
    'form_factor': _BOARD_SIZES,
    'boards': _BOARD_SIZES,
    'size': ['빅타워', '미들타워', '미니타워'],
}
_PREFERRED_ELSEWHERE = [
    'AM5', 'LGA1851', 'LGA1700', 'AM4', 'DDR5', 'DDR4', 'Intel', 'AMD', 'B850', 'B650', 'B760', 'B860', 'Z890',
    'X870',
]
_UNRANKED = 100


def _values(specs: Dict[str, Any], key: str) -> Iterable[Any]:
    value = specs.get(key, ())
    return value if isinstance(value, (tuple, list)) else (value,)


def _requested_values(raw: Any) -> List[str]:
    values = raw if isinstance(raw, list) else str(raw).split(',')
    return sorted({str(value)[:MAX_FILTER_LENGTH] for value in values if str(value)})[:MAX_FILTER_VALUES]


def clean_filters(kind: str, filters: Optional[Dict[str, Any]]) -> Dict[str, List[str]]:
    """Keep the filters this part type offers, with a bounded number of values."""
    allowed = {key for key, _label in FIELDS.get(kind, [])}
    result = {key: _requested_values(raw) for key, raw in (filters or {}).items() if key in allowed and raw}
    if 'series' in result:
        result['series'] = [gpu_series_key(value) or value for value in result['series']]
    if kind == 'gpu' and 'chipset' in result:
        result['chipset'] = [gpu_search_metadata({'chipset': value}).get('chipset', value)
                             for value in result['chipset']]
    return result


def matches_specs(specs: Dict[str, Any], filters: Dict[str, List[str]]) -> bool:
    for key, wanted in filters.items():
        actual = [str(value) for value in _values(specs, key)]
        if key == 'protocol' and 'NVMe' in wanted and any(value.startswith('NVMe') for value in actual):
            continue
        if not set(actual).intersection(wanted):
            return False
    return True


def enrich(item: Dict[str, Any], kind: str) -> Dict[str, Any]:
    return {**item, 'specs': normalize_specs(item, kind)}


def option_label(key: str, value: Any) -> str:
    if key in ('capacity_gb', 'vram_gb'):
        gigabytes = number(value)
        return f'{gigabytes / 1000:g}TB' if gigabytes >= 1000 else f'{gigabytes:g}GB'
    if key == 'generation' and str(value).startswith('Intel '):
        return f'{value}세대'
    if key in _VALUE_TEMPLATES:
        return _VALUE_TEMPLATES[key].format(value)
    return LABELS.get(value, str(value))


def _option_order(key: str, counts: Counter) -> List[str]:
    rank = {value: index for index, value in enumerate(_PREFERRED_VALUES.get(key, _PREFERRED_ELSEWHERE))}
    return sorted(counts, key=lambda value: (rank.get(value, _UNRANKED), -counts[value], value))


def facets(kind: str, rows: Iterable[Dict[str, Any]],
           selected: Optional[Dict[str, List[str]]] = None) -> List[Dict[str, Any]]:
    """Count the products behind each filter option; selected options stay listed at zero."""
    fields = FIELDS.get(kind, ())
    if not fields:
        return []
    selected = selected or {}
    products = [row.get('specs') or normalize_specs(row, kind) for row in rows]
    result = []
    for key, label in fields:
        candidates = products
        if kind == 'mb' and key == 'chipset':
            platform = {name: wanted for name, wanted in selected.items() if name in ('socket', 'platform')}
            candidates = [specs for specs in products if matches_specs(specs, platform)]
        counts: Counter = Counter()
        for specs in candidates:
            counts.update({str(value) for value in _values(specs, key) if value not in ('', None)})
        for value in selected.get(key, []):
            counts.setdefault(value, 0)
        if counts:
            result.append({'key': key, 'label': label, 'counts': dict(counts),
                           'options': [[value, option_label(key, value)] for value in _option_order(key, counts)]})
    return result
