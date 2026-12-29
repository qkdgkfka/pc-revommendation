"""Frame rates of a build in a game: each graphics preset, its evidence and optional graphics modes."""
from __future__ import annotations

from contextlib import contextmanager
import copy
import threading
from typing import Any, Dict, Iterator, List, Optional, Tuple

from bottleneck_estimation import estimate_bottleneck
import game_benchmarks
from game_benchmarks import estimate_from_measurements, load_measurements
import game_database
import graphics_estimates
from graphics_estimates import graphics_scenarios
from product_metadata import clean_visible_text, normalize_text, safe_float, safe_int
import ray_tracing_estimates
import rendering_calibration
from server_catalogs import CATALOGS

from . import utils
from .cache import MemoryCache
from .fps_model import PRESETS, modelled_estimate
from .games import (
    DEFAULT_GAME,
    fps_profile,
    game_frame_cap,
    game_genre_for_id,
    game_profile,
    low1_ratio_for_genres,
    normalized_game_key,
    target_fps_for_game,
)
from .plan_value import value_label, value_metrics
from .revisions import database_stamp, file_stamp, fingerprint

Part = Dict[str, Any]

TIERS = ('low', 'mid', 'high')
_SOURCE_LABELS = {
    'measured_benchmark': '동일 CPU·GPU 실측 참고',
    'benchmark_calibrated': '실측 기반 보정 추정',
    'model_estimate': '모델 추정 · 실측 자료 없음',
}
_UNKNOWN_BOTTLENECK = {
    'estimated': True, 'limiting_component': 'unknown',
    'note': '게임별 실측 자료가 없어 병목을 신뢰성 있게 계산할 수 없습니다',
}
# What must agree between two presets before their frame rates can be compared.
_TEST_CONTEXT = ('source_url', 'reference_cpu', 'reference_ram', 'game_version', 'workload_note')
# The specifications of memory that a visitor may change, with the plausible values.
_MEMORY_GB, _MEMORY_SPEED, _MEMORY_TYPES = range(4, 513), range(1600, 10001), ('ddr4', 'ddr5')

_fps_cache = MemoryCache(max_entries=2048)
_inputs_lock = threading.RLock()
_loaded_revision = None


class _EstimateBatch(threading.local):
    """What the current thread already looked up for the request it is computing."""
    revision = None
    game_keys: Optional[Dict[str, str]] = None


_batch = _EstimateBatch()


@contextmanager
def estimate_batch() -> Iterator[None]:
    """Check the file-backed inputs once for all estimates of one ranking.

    Checking every file per estimate costs more than the estimate itself, and
    a file replaced midway must not mix two data revisions in one ranking.
    """
    if _batch.revision is not None:
        yield  # Already inside a batch of this thread.
        return
    _batch.revision, _batch.game_keys = data_revision(), {}
    try:
        yield
    finally:
        _batch.revision = _batch.game_keys = None


def _game_key(game: Any) -> str:
    known = _batch.game_keys
    if known is None:
        return normalized_game_key(game)
    if game not in known:
        known[game] = normalized_game_key(game)
    return known[game]


def data_revision() -> Tuple[Any, ...]:
    """Identify the data that estimates are based on, and forget what was read from replaced files."""
    global _loaded_revision
    revision = (
        database_stamp(),
        *map(file_stamp, (game_benchmarks.SNAPSHOT_PATH, game_database.DB_PATH, f'{game_database.DB_PATH}-wal',
                          rendering_calibration.CALIBRATION_PATH, ray_tracing_estimates.RT_DATA_PATH)))
    if revision != _loaded_revision:
        with _inputs_lock:
            if revision != _loaded_revision:
                _forget_loaded_data()
                _loaded_revision = revision
    return revision


def _forget_loaded_data() -> None:
    game_benchmarks.clear_caches()
    for load in (graphics_estimates.graphics_measurements, graphics_estimates.feature_support,
                 rendering_calibration.calibration_data, ray_tracing_estimates.rt_data):
        clear = getattr(load, 'cache_clear', None)
        if clear:
            clear()


def find_catalog_part(part_type: str, part_id: Any) -> Optional[Part]:
    key = normalize_text(part_id)
    return next((part for part in CATALOGS.get(part_type, ()) if key and normalize_text(part.get('id')) == key), None)


def _memory_specs(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Read the plausible specifications of memory from a request."""
    capacity, speed, generation = safe_int(raw.get('gb'), 0), safe_int(raw.get('speed'), 0), normalize_text(raw.get('type'))
    return {
        **({'gb': capacity} if capacity in _MEMORY_GB else {}),
        **({'speed': speed} if speed in _MEMORY_SPEED else {}),
        **({'type': generation.upper()} if generation in _MEMORY_TYPES else {}),
    }


def resolve_fps_part(part_type: str, raw: Any) -> Tuple[Optional[Part], str]:
    """Return the reference part with the performance of the requested one, and the requested id.

    Products of a shop carry `performance_ref_id`. Their own price and name stay
    in the interface, while the estimate uses the chip, so that the coolers of
    two manufacturers do not count as different graphics cards.
    """
    request = raw if isinstance(raw, dict) else {}
    requested_id = clean_visible_text(request.get('id') if isinstance(raw, dict) else raw)
    memory = _memory_specs(request) if part_type == 'ram' else {}
    part = find_catalog_part(part_type, request.get('performance_ref_id') or requested_id)
    if part:
        return {**part, **memory}, requested_id or clean_visible_text(part.get('id'))
    if len(memory) == 3:
        # New memory may resemble no reference part, but these three
        # specifications are all that the estimate needs.
        identifier = requested_id or 'live_ram'
        return {'id': identifier, 'name': clean_visible_text(request.get('name')) or 'Live RAM',
                'tier': 'mid', **memory}, identifier
    return None, requested_id


def fps_estimate_response(body: Any) -> Dict[str, Any]:
    """Answer the calculator with the estimates that recommendations use."""
    if not isinstance(body, dict):
        raise ValueError('invalid fps request')
    parts, requested = {}, {}
    for kind in ('gpu', 'cpu', 'ram'):
        part, requested[kind] = resolve_fps_part(kind, body.get(kind))
        if not part:
            raise ValueError(f'unknown {kind}')
        parts[kind] = part
    game = normalized_game_key(body.get('game') or DEFAULT_GAME)
    resolution = utils.resolution_key(body.get('resolution') or '1080')
    refresh = utils.refresh_value(body.get('refresh') or 60)
    tier = normalize_text(body.get('tier') or 'mid')
    if tier not in TIERS:
        tier = 'mid'
    fps = estimate_fps_bundle(parts['gpu'], parts['cpu'], parts['ram'], game, resolution, refresh, [game_genre_for_id(game)])
    attach_graphics_modes(fps, parts['gpu'], parts['cpu'], game, resolution)
    return {'fps': fps, 'input': {**requested, 'game': game, 'resolution': resolution, 'refresh': refresh, 'tier': tier}}


def estimate_fps_bundle(gpu: Part, cpu: Part, ram: Part, game: str, resolution: str, refresh: int,
                        genres: List[str], *, high_only: bool = False) -> Dict[str, Any]:
    """Estimate every graphics preset, or only the high one that ranks candidates."""
    revision = _batch.revision or data_revision()
    game = _game_key(game)
    conditions = (gpu, cpu, ram, game, resolution, refresh, genres, high_only)
    bundle = _fps_cache.get_or_compute(
        (revision, fingerprint(conditions)),
        lambda: _estimate_presets(gpu, cpu, ram, game, resolution, refresh, genres,
                                  ['high'] if high_only else PRESETS), ttl=300)
    return copy.deepcopy(bundle)


def _estimate_presets(gpu: Part, cpu: Part, ram: Part, game: str, resolution: str, refresh: int,
                      genres: List[str], presets) -> Dict[str, Any]:
    averages: Dict[str, float] = {}
    lows: Dict[str, Optional[float]] = {}
    evidence: Dict[str, Dict[str, Any]] = {}
    for preset in presets:
        averages[preset], lows[preset], evidence[preset] = _estimate_preset(gpu, cpu, ram, game, resolution, preset)
    target = target_fps_for_game(refresh, game)
    low1_target = target * low1_ratio_for_genres(genres or [game_profile(game)[0]])
    value = value_metrics(averages['high'], safe_float(gpu.get('price'), 0.0), target, lows['high'], low1_target)
    return {
        'game': game, 'frame_cap': game_frame_cap(game),
        'fps_by_option': averages, 'low1_by_option': lows,
        'avg_fps': averages['high'], 'low1_fps': lows['high'],
        'high_setting_avg_fps': averages['high'], 'high_setting_low1_fps': lows['high'],
        'hz_coverage': round(utils.clamp(averages['high'] / max(1, refresh), 0.0, 1.6), 3),
        'value_label': value_label(value['score']), 'value_score': value['score'],
        'value_fps_per_1000krw': value['fps_per_1000krw'],
        **{field: value[field] for field in ('target_fps', 'target_low1_fps', 'target_coverage',
                                             'low1_target_coverage', 'capacity_label')},
        **_describe_evidence(evidence),
    }


def _estimate_preset(gpu: Part, cpu: Part, ram: Part, game: str, resolution: str,
                     preset: str) -> Tuple[float, Optional[float], Dict[str, Any]]:
    """Return the average, the 1% low where one is known, and the evidence for them."""
    average, low, evidence = (
        estimate_from_measurements(gpu, cpu, ram, game, resolution, preset, fps_profile(game), CATALOGS)
        or modelled_estimate(gpu, cpu, ram, game, resolution, preset))
    cap = game_frame_cap(game)
    evidence['bottleneck'] = estimate_bottleneck(
        gpu, cpu, game, resolution, preset, average, evidence, load_measurements(), CATALOGS, frame_cap=cap)
    if cap:
        average = min(average, cap)
        low = None if low is None else min(low, cap)
        for field in ('range', 'low1_range'):
            if evidence.get(field):
                evidence[field] = {end: round(min(value, cap), 1) for end, value in evidence[field].items()}
    return round(average, 1), None if low is None else round(min(average, max(1.0, low)), 1), evidence


def _describe_evidence(evidence: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Summarize what the presets are based on, mostly by the high one that is shown first."""
    # Presets of different reviews need not form a smooth curve. Say so, instead
    # of sorting or clamping the measured values into a misleading one.
    comparable = len({tuple(item.get(field, '') for field in _TEST_CONTEXT) for item in evidence.values()}) <= 1
    high = evidence['high']
    return {
        'fps_source': high['method'], 'fps_source_label': _SOURCE_LABELS[high['method']],
        'confidence': high['confidence'], 'option_evidence': evidence,
        'preset_comparable': comparable,
        'preset_comparison_note': ('' if comparable else
                                   '옵션별 테스트 출처나 환경이 달라 FPS를 직접 비교하기 어려울 수 있습니다.'),
        'fps_range_by_option': {preset: item['range'] for preset, item in evidence.items()},
        'benchmark_source_url': high['source_url'], 'benchmark_source_title': high['source_title'],
        'benchmark_reference_gpu': high['reference_gpu'], 'benchmark_reference_cpu': high['reference_cpu'],
        'benchmark_conditions': high['conditions'], 'estimation_notes': high['notes'],
        'low1_is_estimated': high['low1_estimated'], 'low1_method': high['low1_method'],
        'low1_confidence': high['low1_confidence'],
        'low1_range_by_option': {preset: item.get('low1_range') for preset, item in evidence.items()},
        'bottleneck': high.get('bottleneck', _UNKNOWN_BOTTLENECK),
        'bottleneck_by_option': {preset: item.get('bottleneck') for preset, item in evidence.items()},
    }


def attach_graphics_modes(fps: Dict[str, Any], gpu: Part, cpu: Part, game: str, resolution: str) -> None:
    """Add what upscaling, frame generation and ray tracing change, as far as it was measured."""
    data_revision()

    def native_fps(row: Dict[str, Any]) -> float:
        """Return the frame rate without the measured mode, on the system it was measured with."""
        conditions = ('game', 'gpu_id', 'cpu_id', 'resolution', 'preset', 'source_url')
        measured = next((item['avg_fps'] for item in load_measurements()
                         if all(item.get(key) == row.get(key) for key in conditions)), None)
        if measured:
            return measured
        estimate = estimate_from_measurements(
            find_catalog_part('gpu', row['gpu_id']) or gpu, find_catalog_part('cpu', row['cpu_id']) or cpu,
            {'gb': 32}, game, row['resolution'], row['preset'], fps_profile(game), CATALOGS)
        return estimate[0] if estimate else fps['fps_by_option'][row['preset']]

    fps['graphics_modes'] = graphics_scenarios(gpu, cpu, game, resolution, fps, native_fps)
