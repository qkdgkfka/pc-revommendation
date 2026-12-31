"""Native frame rates that reviews measured, and which of them says most about a configuration."""
from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
import math
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlsplit

from ..common.numbers import positive_number
from . import game_database
from .benchmark_interpolation import gpu_performance, review_context

Part = Dict[str, Any]
Row = Dict[str, Any]

RESOLUTIONS = ('1080', '1440', '2160')
PRESET_ORDER = {'low': 0, 'medium': 1, 'high': 2, 'ultra': 3}
_REQUIRED_TEXTS = ('game', 'cpu_id', 'gpu_id', 'source_url', 'source_title', 'reference_cpu', 'preset_label',
                   'published_at', 'evidence_sha256')
# Labels give the capacity once ("32 GB", "2x16GB") or by module ("16GB x 2").
_MODULES = re.compile(r'(?<![\w.])(\d+(?:\.\d+)?)\s*(?:GB|GiB)\s*[x×]\s*(\d+)\b', re.I)
_CAPACITY = re.compile(r'(?<![\w.])(?:(\d+)\s*[x×]\s*)?(\d+(?:\.\d+)?)\s*(?:GB|GiB)\b', re.I)


@lru_cache(maxsize=1)
def load_measurements() -> Tuple[Row, ...]:
    """Return the reviewed observations that are complete enough to compare."""
    data = game_database.reviewed_data()
    rows, collected_at = data.get('measurements'), data.get('collected_at', '')
    return tuple({**row, 'avg_fps': positive_number(row['avg_fps']), 'low1_fps': positive_number(row.get('low1_fps')),
                  'collected_at': collected_at}
                 for row in (rows if isinstance(rows, list) else ()) if isinstance(row, dict) and _is_comparable(row))


def _is_comparable(row: Row) -> bool:
    if not all(isinstance(row.get(key), str) and row[key].strip() for key in _REQUIRED_TEXTS):
        return False
    average, low = positive_number(row.get('avg_fps')), positive_number(row.get('low1_fps'))
    return (average is not None and (row.get('low1_fps') is None or low is not None and low <= average)
            and row.get('resolution') in RESOLUTIONS and row.get('preset') in PRESET_ORDER
            and row.get('ray_tracing') is False and row.get('frame_generation') is False
            and row.get('upscaling') == 'native'
            and re.fullmatch(r'[0-9a-fA-F]{64}', row['evidence_sha256']) is not None
            and _is_secure_url(row['source_url']))


def _is_secure_url(url: str) -> bool:
    try:
        source = urlsplit(url)
        return source.scheme == 'https' and bool(source.hostname)
    except ValueError:
        return False


def reference_ram_capacity(row: Row) -> Optional[float]:
    """Return the memory of the test system in GB. A label such as DDR5-6000 CL30 does not tell it."""
    capacity = positive_number(row.get('reference_ram_gb'))
    if capacity is not None:
        return capacity
    label = str(row.get('reference_ram') or '')
    modules = _MODULES.search(label)
    if modules:
        return float(modules[1]) * float(modules[2])
    total = _CAPACITY.search(label)
    return float(total[1] or 1) * float(total[2]) if total else None


class _IdentityKey:
    """Cache snapshots/catalog lists without rehashing every row.

    Retaining the object prevents id reuse. Replacing a snapshot or catalog list
    invalidates its index automatically; in-place structural edits should call
    clear_caches(). Existing catalog row dictionaries remain live in the index.
    """
    __slots__ = ('value', 'length')

    def __init__(self, value: Sequence[Dict[str, Any]]) -> None:
        self.value, self.length = value, len(value)

    def __hash__(self) -> int:
        return hash((id(self.value), self.length))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _IdentityKey) and self.value is other.value and self.length == other.length


class Measurements:
    """Observations, together with the catalogs of the parts that they name."""

    def __init__(self, rows: Sequence[Row], catalogs: Mapping[str, Sequence[Part]]) -> None:
        self._rows = _IdentityKey(rows)
        self._gpus, self._cpus = _IdentityKey(catalogs.get('gpu', ())), _IdentityKey(catalogs.get('cpu', ()))
        self.gpus, self.cpus = _catalog_index(self._gpus), _catalog_index(self._cpus)

    def closest(self, game: str, gpu_id: str, cpu_id: str, resolution: str, preset: str, *,
                with_low: bool = False) -> Optional[Tuple[Row, Tuple[Row, ...]]]:
        """Return the row that says most about a configuration, and all rows of its game.

        Only rows that also give the 1% low count `with_low`.
        """
        rows = _low_measurements(self._rows) if with_low else self._rows
        row = _closest_row(game, gpu_id, cpu_id, resolution, preset, rows, self._gpus, self._cpus)
        return (row, _measurement_index(rows)[0][game]) if row else None

    def fastest(self, row: Row) -> Row:
        """Return the highest frame rate of the same processor in the same test."""
        return _measurement_index(self._rows)[1][_test_group(row)]


def _test_group(row: Row) -> Tuple[Any, ...]:
    return (row['cpu_id'], *review_context(row))


@lru_cache(maxsize=2)
def _measurement_index(key: _IdentityKey) -> Tuple[Dict[str, Tuple[Row, ...]], Dict[Tuple[Any, ...], Row]]:
    """Return the rows of each game, and the fastest one of each test."""
    # Average and 1% Low estimates alternate between the full snapshot and its
    # low-only subset. Retain both so each estimate can reuse their indexes.
    by_game: Dict[str, List[Row]] = defaultdict(list)
    fastest: Dict[Tuple[Any, ...], Row] = {}
    for row in key.value:
        by_game[row['game']].append(row)
        group = _test_group(row)
        if group not in fastest or row['avg_fps'] > fastest[group]['avg_fps']:
            fastest[group] = row
    return {game: tuple(rows) for game, rows in by_game.items()}, fastest


@lru_cache(maxsize=1)
def _low_measurements(key: _IdentityKey) -> _IdentityKey:
    # Average-only reviews must not hide another review's measured lows.
    return _IdentityKey(tuple(row for row in key.value if row.get('low1_fps')))


@lru_cache(maxsize=8)
def _catalog_index(key: _IdentityKey) -> Dict[str, Part]:
    return {part['id']: part for part in key.value if isinstance(part, dict) and part.get('id')}


@lru_cache(maxsize=2048)
def _closest_row(game: str, gpu_id: str, cpu_id: str, resolution: str, preset: str,
                 rows: _IdentityKey, gpus: _IdentityKey, cpus: _IdentityKey) -> Optional[Row]:
    gpu_index, cpu_index = _catalog_index(gpus), _catalog_index(cpus)
    target = gpu_performance(gpu_index.get(gpu_id, {}), resolution)

    def distance(row: Row) -> float:
        source = gpu_performance(gpu_index[row['gpu_id']], resolution)
        return abs(math.log(target / source)) if source and target else math.inf

    # Exact conditions win, including CPU when two reviews test the same GPU.
    # Prefer measured requested settings to a generic preset conversion. Within
    # that preset, retain the GPU's evidence for paired resolution transfers.
    return max((row for row in _measurement_index(rows)[0].get(game, ())
                if row['gpu_id'] in gpu_index and row['cpu_id'] in cpu_index), default=None, key=lambda row: (
        (row['gpu_id'], row['cpu_id'], row['resolution'], row['preset']) == (gpu_id, cpu_id, resolution, preset),
        -abs(PRESET_ORDER[row['preset']] - PRESET_ORDER[preset]),
        row['gpu_id'] == gpu_id, row['resolution'] == resolution, row['cpu_id'] == cpu_id,
        -abs(int(row['resolution']) - int(resolution)), -distance(row)))


def clear_caches() -> None:
    """Call after an in-process benchmark refresh or structural catalog edit."""
    for cached in (load_measurements, _measurement_index, _low_measurements, _catalog_index, _closest_row):
        cached.cache_clear()
