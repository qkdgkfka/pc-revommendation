"""Frame-time estimates calibrated from paired SR and FG observations.

Effective overhead includes scheduling/presentation work; it is not a latency
measurement. Cross-game/hardware predictions remain estimates with heuristic
bounds. DLSS and FSR observations are never pooled together.
"""
from __future__ import annotations

from functools import lru_cache
import json
import math
import re
from statistics import median
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..catalogs.part_catalog import GPU_CATALOG
from ..common.numbers import positive_number
from ..paths import DATA_DIR
from . import game_database
from .measurements import RESOLUTIONS

Part = Mapping[str, Any]
Pair = Dict[str, Any]

CALIBRATION_PATH = DATA_DIR / 'rendering_calibration.json'
_SAME_TEST = ('game', 'gpu_id', 'cpu_id', 'resolution', 'preset', 'source_url')
_SAME_PAIR = ('technology', 'technology_version', 'game', 'gpu_id', 'cpu_id', 'resolution', 'source_url')
_RAY_TRACED = re.compile(r'full ray|mandatory RT|ray.tracing', re.I)


def snapshot_quality_pairs(data: Mapping[str, Any]) -> List[Pair]:
    """Only pair native and Quality averages from the same reviewed conditions."""
    natives: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
    for row in data.get('measurements', []):
        if row.get('ray_tracing') is False and row.get('frame_generation') is False and row.get('upscaling') == 'native':
            natives.setdefault(tuple(map(row.get, _SAME_TEST)), row)
    pairs = []
    for row in data.get('graphics_measurements', []):
        mode, native = _quality_mode(row), natives.get(tuple(map(row.get, _SAME_TEST)))
        if mode and native:
            pairs.append({**row, 'technology': mode[0], 'technology_version': mode[1], 'quality': 'Quality',
                          'native_fps': native['avg_fps'], 'upscale_fps': row['avg_fps'],
                          'conditions': row.get('note') or row.get('workload_note', '')})
    return pairs


def _quality_mode(row: Mapping[str, Any]) -> Optional[Tuple[str, Optional[str]]]:
    """Return the technology and its version if a row was measured with nothing but the Quality mode."""
    if row.get('mode') != 'upscale' or row.get('generated') or row.get('ray_tracing') is True:
        return None
    match = re.fullmatch(r'(DLSS|FSR)(?: ([\d.]+))? Quality', row.get('upscaling') or row.get('label', ''))
    if not match:
        return None
    technology, number = match.groups()
    version = f'{technology} {number}' if number else row.get('technology_version')
    # A generic label cannot establish which FSR algorithm was measured.
    return None if technology == 'FSR' and not version else (technology, version)


@lru_cache(maxsize=1)
def calibration_data() -> Dict[str, Any]:
    """Return the reviewed pairs with and without a feature, and what is known about the support of FSR."""
    data, reviewed = game_database.reviewed_data(), _reviewed_file()
    # A native-data refresh must not erase independently reviewed SR/FG data.
    # An explicitly supplied snapshot field takes precedence, even when empty.
    data = {**reviewed, **data}
    generation = [_with_numbers(row, 'base_fps', 'display_fps') for row in data.get('fg_calibration', [])]
    upscaling = [_with_numbers(row, 'native_fps', 'upscale_fps')
                 for row in (*data.get('upscale_calibration', []), *snapshot_quality_pairs(data))]
    return {
        'fg_calibration': [row for row in generation if row and row.get('factor') in (2, 3, 4)
                           and row['display_fps'] < row['base_fps'] * row['factor']],
        'upscale_calibration': list({tuple(map(row.get, _SAME_PAIR)): row for row in upscaling if row}.values()),
        'fsr_support': data.get('fsr_support', {}),
    }


def _reviewed_file() -> Dict[str, Any]:
    try:
        reviewed = json.loads(CALIBRATION_PATH.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return reviewed if isinstance(reviewed, dict) else {}


def _with_numbers(row: Any, *fields: str) -> Optional[Pair]:
    """Return a pair with its frame rates as numbers, or None if anything that it needs is missing."""
    if not isinstance(row, dict):
        return None
    numbers = {field: positive_number(row.get(field)) for field in fields}
    known = (all(numbers.values()) and row.get('technology') in ('DLSS', 'FSR')
             and isinstance(row.get('game'), str) and isinstance(row.get('gpu_id'), str)
             and str(row.get('resolution')) in RESOLUTIONS
             and str(row.get('source_url')).startswith('https://')
             and re.fullmatch(r'[0-9a-f]{64}', str(row.get('evidence_sha256'))))
    return {**row, **numbers} if known else None


def _catalog_card(gpu: Part) -> Part:
    identifier = gpu.get('performance_ref_id') or gpu.get('id')
    return next((card for card in GPU_CATALOG if card['id'] == identifier), gpu)


def selected_pairs(kind: str, technology: str, gpu: Part, game: str, resolution: Any, factor: Optional[int] = None, *,
                   cohort_generation: bool = True, version: Optional[str] = None) -> List[Pair]:
    """Return the pairs that say most about a configuration."""
    card = _catalog_card(gpu).get('id') or ''
    generation = re.search(r'rtx[45]', card)

    def same_generation(row: Pair) -> bool:
        return generation is not None and generation[0] in row['gpu_id']

    def same_game(row: Pair) -> bool:
        return row['game'] == game

    def same_card(row: Pair) -> bool:
        return row['gpu_id'] == card

    def same_resolution(row: Pair) -> bool:
        return str(row['resolution']) == str(resolution)

    if kind == 'upscale_calibration':
        # Resolution changes the SR workload materially. Prefer the requested
        # output resolution over another game's same-GPU chart at a different one.
        preferences = [same_game, same_resolution, same_card]
    elif technology != 'DLSS':
        preferences = [same_game, same_card, same_resolution]
    elif cohort_generation:
        # Keep 2x and 4x on the same hardware-generation cohort: an older game's
        # DLSS3/RTX4070 pair must not supply 2x while DLSS4/RTX50 supplies 4x.
        preferences = [same_generation, same_game, same_card, same_resolution]
    else:
        preferences = [same_game, same_generation, same_card, same_resolution]
    rows = [row for row in calibration_data()[kind] if row['technology'] == technology
            and (factor is None or row['factor'] == factor)
            and (technology != 'FSR' or version is None or (row.get('technology_version') or 'FSR 3') == version)]
    for preferred in preferences:
        rows = [row for row in rows if preferred(row)] or rows
    return rows


def upscale_prediction(native: float, gpu: Part, game: str, resolution: Any, technology: str,
                       bottleneck: Mapping[str, Any], *, version: Optional[str] = None,
                       ) -> Optional[Tuple[float, List[Pair]]]:
    """Return the frame rate with the Quality mode and the pairs that it is based on, or None without any."""
    if not math.isfinite(native) or native <= 0:
        return None
    samples = selected_pairs('upscale_calibration', technology, gpu, game, resolution, version=version)
    if not samples:
        return None
    # A hardware comparison percentage is not a CPU busy-time fraction.
    # Apply the observed GPU gain, then limit the overlapping pipeline once.
    value = native / median(row['native_fps'] / row['upscale_fps'] for row in samples)
    # Without an isolated CPU ceiling, stay within the same CPU's best tested
    # GPU result. This is a conservative interpolation bound, not a CPU limit.
    limit = float(bottleneck.get('cpu_fps_ceiling') or bottleneck.get('gpu_reference_fps') or value)
    return min(value, max(native, limit)), samples


def fg_prediction(base: float, gpu: Part, game: str, resolution: Any, technology: str, factor: int, *,
                  cohort_generation: bool = True, version: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Return the displayed frame rate with generated frames and what it is based on, or None without any pair."""
    samples = selected_pairs('fg_calibration', technology, gpu, game, resolution, factor,
                             cohort_generation=cohort_generation, version=version)
    if not samples or not math.isfinite(base) or base <= 0:
        return None
    cost = median(_generation_cost(row, factor, gpu, resolution) for row in samples)
    # Outside original conditions do not extrapolate beyond the observed
    # median gain. This also avoids near-4x claims at low base FPS.
    gains = [row['display_fps'] / row['base_fps'] for row in samples]
    display = min(factor * 1000 / (1000 / base + cost), base * median(gains))
    return {
        'avg_fps': round(display, 1), 'render_fps': round(display / factor, 1), 'base_render_fps': round(base, 1),
        'overhead_ms': round(1000 * factor / display - 1000 / base, 3), 'calibration_overhead_ms': round(cost, 3),
        'observed_gain_limit': round(median(gains), 3),
        'range': {'min': round(display * .65, 1), 'max': round(min(display * 1.25, base * max(gains)), 1)},
        **calibration_context(samples, game),
    }


def _generation_cost(row: Pair, factor: int, gpu: Part, resolution: Any) -> float:
    """Return the milliseconds that generating frames would cost a card for each rendered one."""
    cost = 1000 * factor / row['display_fps'] - 1000 / row['base_fps']
    tested, target = (float(_catalog_card(card).get('perf_2160') or 0) for card in ({'id': row['gpu_id']}, gpu))
    # Pixel count and catalog throughput are extrapolation assumptions,
    # not measurements of tensor/optical-flow throughput.
    pixels = (int(resolution) / int(row['resolution'])) ** 2
    return cost * pixels * (tested / target if tested and target else 1.0)


def calibration_context(samples: Sequence[Pair], game: str) -> Dict[str, Any]:
    """Human-readable reference conditions, without claiming a matching scene."""
    same_game = all(row['game'] == game for row in samples)
    ray_traced = any(row.get('ray_tracing') or _RAY_TRACED.search(row.get('conditions', '')) for row in samples)
    return {
        'calibration_scope': 'same_game' if same_game else 'cross_game',
        'calibration_basis': '동일 게임의 실측 기준' if same_game else '다른 게임의 실측 기준 · 오차가 클 수 있음',
        'calibration_sample_count': len(samples),
        'calibration_sources': sorted({row['source_url'] for row in samples}),
        'calibration_references': [
            {'game': row['game'], 'gpu_id': row['gpu_id'], 'resolution': str(row['resolution']),
             'conditions': row.get('conditions', ''), 'source_url': row['source_url']} for row in samples],
        'calibration_workload_note': 'RT가 켜진 측정의 처리 비용을 반영한 추정' if ray_traced else '',
        'reference_resolution': ' / '.join(sorted({str(row['resolution']) for row in samples})),
    }
