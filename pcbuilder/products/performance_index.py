"""A 0-100 index that compares parts of the same kind, shown next to their price."""
from __future__ import annotations

from typing import Any, Dict, Set, Tuple

from ..common.numbers import clamp, safe_float
from .product_parsing import normalize_text


def gpu_base_perf(gpu: Dict[str, Any], resolution: str) -> float:
    """Return a card's raster index, scaled from a lower resolution if that is all that is known."""
    if resolution == '2160':
        return safe_float(gpu.get('perf_2160'), safe_float(gpu.get('perf_1440')) * 0.62)
    if resolution == '1440':
        return safe_float(gpu.get('perf_1440'), safe_float(gpu.get('perf_1080')) * 0.72)
    return safe_float(gpu.get('perf_1080'), 0.0)


def _gpu(part: Dict[str, Any], _name: str, _tags: Set[str]) -> float:
    return gpu_base_perf(part, '1440')


def _cpu(part: Dict[str, Any], _name: str, _tags: Set[str]) -> float:
    return safe_float(part.get('perf'), 0.0)


def _ram(part: Dict[str, Any], _name: str, _tags: Set[str]) -> float:
    capacity = min(72.0, safe_float(part.get('gb'), 0.0) / 64.0 * 72.0)
    bandwidth = min(24.0, max(0.0, (safe_float(part.get('speed'), 0.0) - 2400.0) / 55.0))
    return capacity + bandwidth + (5.0 if normalize_text(part.get('type')) == 'ddr5' else 0.0)


def _mb(part: Dict[str, Any], _name: str, _tags: Set[str]) -> float:
    socket = normalize_text(part.get('socket'))
    return (46.0 + (18.0 if normalize_text(part.get('ram_type')) == 'ddr5' else 0.0)
            + (16.0 if socket in {'am5', 'lga1851'} else 10.0 if socket == 'lga1700' else 4.0)
            + {'high': 16.0, 'mid': 9.0, 'low': 3.0}.get(normalize_text(part.get('tier')), 0.0))


def _storage(part: Dict[str, Any], name: str, tags: Set[str]) -> float:
    if 'gen5' in name or 'gen5' in tags:
        speed = 42.0
    elif 'gen4' in name or 'gen4' in tags or 'nvme' in name:
        speed = 30.0
    elif 'sata' in name or 'sata' in tags:
        speed = 12.0
    else:
        speed = 20.0
    return min(55.0, safe_float(part.get('capacity'), 0.0) / 4000.0 * 55.0) + speed


def _hdd(part: Dict[str, Any], _name: str, _tags: Set[str]) -> float:
    rpm = safe_float(part.get('rpm'), 0.0)
    return (min(78.0, safe_float(part.get('capacity'), 0.0) / 12000.0 * 78.0)
            + (18.0 if rpm >= 7200 else 10.0 if rpm else 0.0))


def _psu(part: Dict[str, Any], name: str, _tags: Set[str]) -> float:
    watt = safe_float(part.get('watt'), safe_float(part.get('recommendedWatt'), 0.0))
    efficiency = 22.0 if 'platinum' in name else 16.0 if 'gold' in name else 8.0 if 'bronze' in name else 0.0
    return min(78.0, watt / 1200.0 * 78.0) + efficiency


def _case(part: Dict[str, Any], _name: str, tags: Set[str]) -> float:
    return ({'low': 48.0, 'mid': 66.0, 'high': 82.0}.get(normalize_text(part.get('tier')), 52.0)
            + (8.0 if 'airflow' in tags else 0.0))


def _software(part: Dict[str, Any], name: str, tags: Set[str]) -> float:
    if normalize_text(part.get('license')) == 'none':
        return 0.0
    return (48.0 + (28.0 if 'pro' in name or 'business' in tags else 0.0)
            + (20.0 if 'creative' in tags or 'video' in tags else 0.0))


_INDEXES = {
    'gpu': (_gpu, 'QHD 래스터 지수'),
    'cpu': (_cpu, 'CPU 처리 지수'),
    'ram': (_ram, '메모리 용량·대역폭 지수'),
    'mb': (_mb, '확장성·전원부 지수'),
    'storage': (_storage, '저장공간·속도 지수'),
    'hdd': (_hdd, '저장공간·회전수 지수'),
    'psu': (_psu, '출력·효율 지수'),
    'case': (_case, '냉각·확장성 지수'),
    'software': (_software, '소프트웨어 구성 지수'),
}


def component_performance_index(part: Dict[str, Any], part_type: str) -> Tuple[float, str]:
    """Return the index of a part and the name of what it measures."""
    if part_type not in _INDEXES:
        return 0.0, '성능 지수'
    measure, label = _INDEXES[part_type]
    tags = {normalize_text(tag) for tag in part.get('tags', [])}
    return clamp(measure(part, normalize_text(part.get('name')), tags), 0.0, 100.0), label
