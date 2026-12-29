"""Estimate frame rates from general card benchmarks, for games without measurements of their own."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from product_metadata import canonical_name, normalize_text, safe_float
from server_catalogs import BENCHMARK_FPS_BY_GPU

from . import database
from . import runtime as state
from .games import fps_profile, game_key_variants, game_profile
from .performance_index import gpu_base_perf
from .utils import clamp

Part = Dict[str, Any]
Fps = Tuple[float, float]  # Average and 1% low.

PRESETS = ('low', 'medium', 'high', 'ultra')
_PRESET_SPEED = {'low': 1.45, 'medium': 1.12, 'high': 1.00, 'ultra': 0.83}
_CPU_PRESET_SPEED = {'low': 1.18, 'medium': 1.08, 'high': 1.0, 'ultra': 0.94}
_RESOLUTION_SPEED = {'1080': 4.30, '1440': 2.95, '2160': 1.72}
_GENRE_ADJUSTMENT = {'fps': 1.18, 'rpg': 0.92, 'mmo': 1.05, 'sim': 0.86}
# The stored presets that come closest to one that was not measured.
_SIMILAR_PRESETS = {
    'low': ('medium', 'high'), 'medium': ('high',), 'high': ('medium', 'ultra'), 'ultra': ('high',),
}


def db_lookup_benchmarks(part: Part, game: str, fallback_all: bool = True) -> List[Dict[str, Any]]:
    """Return the stored benchmarks of a part in a game, or in all games when it has none there."""
    database.ensure_db_cache_loaded()
    name = canonical_name(part.get('name'))
    key = (name, normalize_text(game).replace(' ', '_'), bool(fallback_all))
    found = state.BENCHMARK_LOOKUP_CACHE.get(key)
    if found is None:
        found = state.BENCHMARK_LOOKUP_CACHE[key] = tuple(_find_benchmarks(name, game, fallback_all))
    return list(found)


def _find_benchmarks(name: str, game: str, fallback_all: bool) -> List[Dict[str, Any]]:
    stored = state.DB_CACHE.get('benchmarks_by_name', {})
    by_game = stored.get(database._best_match_key(name, stored), {})
    for variant in sorted(game_key_variants(game)):
        if by_game.get(variant):
            return by_game[variant]
    return [row for rows in by_game.values() for row in rows] if fallback_all else []


def benchmark_row_for_gpu(gpu: Part) -> Optional[Dict[str, float]]:
    """Return the built-in averages of many games for a card."""
    return BENCHMARK_FPS_BY_GPU.get(normalize_text(gpu.get('id'))) or BENCHMARK_FPS_BY_GPU.get(canonical_name(gpu.get('name')))


def quality_scale(resolution: str, preset: str) -> float:
    """Return how much faster a preset runs than the high one."""
    if preset == 'low':
        return 1.14 * 1.24 if resolution == '1080' else 1.46
    return {'ultra': 0.83, 'medium': 1.24}.get(preset, 1.0)


def adjust_benchmark_quality(average: float, low: float, source: str, target: str, resolution: str) -> Fps:
    ratio = quality_scale(resolution, target) / max(0.01, quality_scale(resolution, source))
    return average * ratio, low * ratio


def average_benchmark_rows(rows: List[Dict[str, Any]]) -> Optional[Fps]:
    averages = [fps for fps in (safe_float(row.get('avg_fps')) for row in rows) if fps > 0]
    if not averages:
        return None
    lows = [fps for fps in (safe_float(row.get('low1_fps')) for row in rows) if fps > 0]
    average = sum(averages) / len(averages)
    return average, sum(lows) / len(lows) if lows else average * 0.8


def estimate_fps_from_db(gpu: Part, game: str, resolution: str, preset: str) -> Optional[Fps]:
    """Average the stored benchmarks of a card, adjusted from the nearest preset that was measured."""
    # Different resolutions cannot be averaged into the requested resolution.
    rows = [row for row in db_lookup_benchmarks(gpu, game, fallback_all=False) if row.get('resolution') == resolution]

    def average(source: str) -> Optional[Fps]:
        return average_benchmark_rows([row for row in rows if normalize_text(row.get('setting')) == source])

    found = average(preset)
    if not found:
        source = next((name for name in _SIMILAR_PRESETS.get(preset, ()) if average(name)), None)
        found = (adjust_benchmark_quality(*average(source), source, preset, resolution) if source
                 else average_benchmark_rows(rows))
    return (round(found[0], 1), round(found[1], 1)) if found else None


def hierarchy_fps(gpu: Part, resolution: str, preset: str) -> Optional[float]:
    """Return what a card reaches on average over many games."""
    full_hd = resolution == '1080'
    # In Full HD the medium preset was measured itself, and low is derived from it.
    base_preset = 'medium' if full_hd and preset in ('low', 'medium') else 'high'
    stored = estimate_fps_from_db(gpu, 'average_games', resolution, base_preset)
    if stored:
        base = stored[0]
    else:
        averages = benchmark_row_for_gpu(gpu)
        if not averages:
            return None
        base = averages[('m' if base_preset == 'medium' else 'h') + resolution]
    if preset == base_preset:
        return base
    return base * {'ultra': 0.83, 'medium': 1.24}.get(preset, 1.14 if full_hd else 1.46)


def _cpu_ceiling(cpu: Part, game: str, resolution: str, preset: str) -> float:
    """Return the frame rate that a processor allows in a game, whatever the card."""
    limits = fps_profile(game)['cpu_cap']
    limit = limits.get(resolution, fps_profile('default')['cpu_cap'][resolution])
    speed = clamp(safe_float(cpu.get('perf'), 0.0) / 100.0, 0.16, 1.08)
    return limit * (0.48 + speed * 0.64) * _CPU_PRESET_SPEED.get(preset, 1.0)


def cpu_fps_factor(cpu: Part, game: str, resolution: str, preset: str, card_fps: float) -> float:
    ceiling = _cpu_ceiling(cpu, game, resolution, preset)
    if card_fps <= ceiling:
        return 1.0
    return 1.0 - fps_profile(game)['cpu_weight'] * (1.0 - max(0.38, ceiling / max(1.0, card_fps)))


def ram_fps_factor(ram: Part, game: str) -> float:
    hungry = fps_profile(game).get('ram_hungry')
    capacity = safe_float(ram.get('gb'), 16.0)
    if capacity <= 8:
        return 0.88 if hungry else 0.94
    if hungry and capacity < 32:
        return 0.96
    factor = 1.0
    if capacity >= 32:
        factor += 0.015 if hungry else 0.006
    speed = safe_float(ram.get('speed'), 0.0)
    if normalize_text(ram.get('type')) == 'ddr5':
        factor += 0.012 if speed >= 5600 else 0.006
    elif normalize_text(ram.get('type')) == 'ddr4' and speed >= 3200:
        factor += 0.004
    return round(min(1.035, factor), 4)


def estimate_fps_from_catalog(gpu: Part, cpu: Part, ram: Part, game: str, resolution: str, preset: str) -> float:
    """Estimate the average frame rate from general benchmarks and the workload of the game."""
    known = hierarchy_fps(gpu, resolution, preset)
    if known is not None:
        card_fps = known * fps_profile(game)['scale'].get(resolution, 1.0)
    else:
        genre, speed = game_profile(game)
        card_fps = (max(1.0, gpu_base_perf(gpu, resolution)) * _RESOLUTION_SPEED.get(resolution, 2.6)
                    * speed * _PRESET_SPEED.get(preset, 1.0) * _GENRE_ADJUSTMENT.get(genre, 1.0))
    return round(max(5.0, card_fps * cpu_fps_factor(cpu, game, resolution, preset, card_fps) * ram_fps_factor(ram, game)), 1)


def modelled_estimate(gpu: Part, cpu: Part, ram: Part, game: str, resolution: str, preset: str) -> Tuple[float, None, Dict[str, Any]]:
    """Return the average, no 1% low, and how little the estimate is based on."""
    average = estimate_fps_from_catalog(gpu, cpu, ram, game, resolution, preset)
    cpu_ceiling = _cpu_ceiling(cpu, game, resolution, preset)
    gpu_ceiling = max(average, hierarchy_fps(gpu, resolution, preset) or average) * fps_profile(game)['scale'][resolution]
    cpu_penalty = max(0, 1 - average / max(average, gpu_ceiling)) * 100
    gpu_penalty = max(0, 1 - average / max(average, cpu_ceiling)) * 100
    return average, None, {
        'method': 'model_estimate', 'confidence': 'low',
        'low1_estimated': True, 'low1_method': 'unavailable', 'low1_confidence': 'unavailable', 'low1_range': None,
        'low1_unavailable_reason': '해당 게임의 검증된 1% Low 실측 자료가 없습니다',
        'source_url': '', 'source_title': '', 'reference_gpu': '', 'reference_cpu': '',
        'conditions': '게임별 실측 자료 없음 · Native · RT/프레임 생성 OFF',
        'range': {'min': round(average * .60, 1), 'max': round(average * 1.40, 1)},
        'range_method': 'heuristic_allowance_not_statistical_interval',
        'notes': ['해당 게임의 검증된 실측 데이터가 없어 GPU 지수와 게임 부하 모델로 추정했습니다',
                  '1% Low 실측 자료 없음 · 고정 비율로 생성하지 않습니다'],
        'bottleneck': {
            'estimated': True, 'method': 'workload_model',
            'limiting_component': 'cpu' if cpu_penalty > gpu_penalty else 'gpu',
            'cpu_penalty_pct': cpu_penalty, 'gpu_penalty_pct': gpu_penalty,
            'cpu_fps_ceiling': cpu_ceiling, 'gpu_fps_ceiling': gpu_ceiling,
            'note': '게임 부하 모델 추정 · 실측 병목률 아님',
        },
    }
