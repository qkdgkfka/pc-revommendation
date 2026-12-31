"""Native RT comparisons from paired review observations, never global RT ratios."""
from __future__ import annotations

from functools import lru_cache
import json
import math
from typing import Any, Dict, Iterable, Mapping, Optional

from ..paths import DATA_DIR

Part = Mapping[str, Any]
Row = Dict[str, Any]

RT_DATA_PATH = DATA_DIR / 'ray_tracing.json'


@lru_cache(maxsize=1)
def rt_data() -> Dict[str, Any]:
    try:
        return json.loads(RT_DATA_PATH.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _positive(value: Any) -> Any:
    """Return a measured value unchanged, or None for anything that cannot be one."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) and value > 0 else None


def _reviewed_pair(pairs: Iterable[Row], game: str, gpu_id: Any, resolution: Any) -> Optional[Row]:
    """Return the frame rates of a card with and without ray tracing, and nothing else changed."""
    wanted = {'game': game, 'gpu_id': gpu_id, 'upscaling': 'native'}
    candidates = [row for row in pairs if all(row.get(key) == value for key, value in wanted.items())
                  and str(row.get('resolution')) == str(resolution)
                  and row.get('ray_tracing') is True and row.get('frame_generation') is False
                  and _positive(row.get('native_fps')) and _positive(row.get('rt_fps'))
                  and row['rt_fps'] <= row['native_fps']]
    # Prefer the reference board; retain the actual board name for other SKUs.
    return min(candidates, default=None, key=lambda row: (
        'Founders Edition' not in row.get('gpu_model', ''), row.get('gpu_model', '')))


def ray_tracing_scenario(gpu: Part, cpu: Part, game: str, resolution: Any, fps: Mapping[str, Any]) -> Optional[Row]:
    """Return what ray tracing costs, that it was not measured, or None for a game without it."""
    data = rt_data()
    pairs = data.get('pairs', [])
    if game not in data.get('support', {}) and not any(row.get('game') == game for row in pairs):
        return None
    gpu_id, cpu_id = (part.get('performance_ref_id') or part.get('id') for part in (gpu, cpu))
    row = _reviewed_pair(pairs, game, gpu_id, resolution)
    same_cpu = row is not None and cpu_id == row['cpu_id']
    average = _positive(fps.get('fps_by_option', {}).get(row['preset'])) if row and not same_cpu else None
    if row is None or not same_cpu and not average:
        return {'id': 'rt_unavailable', 'label': '레이 트레이싱 · RT', 'supported': False, 'game_supported': True,
                'avg_fps': None, 'method': 'unavailable',
                'note': 'RT 지원 게임이지만 이 GPU·해상도의 비교 측정 자료가 부족합니다.'}
    # CPU transfers remain estimates. Do not invent gains over the review CPU.
    scale = 1.0 if same_cpu else min(1.0, average / row['native_fps'])
    cap = _positive(fps.get('frame_cap')) or math.inf
    off, on = min(row['native_fps'] * scale, cap), min(row['rt_fps'] * scale, cap)
    low, off_low = _positive(row.get('low1_fps')), _positive(row.get('native_low1_fps'))
    if not same_cpu:
        # Another processor paces the frames differently: never more evenly than it does without ray tracing.
        native_low = _positive((fps.get('low1_by_option') or {}).get(row['preset']))
        steadiness = native_low / average if native_low else None
        low = on * min(steadiness, low / row['rt_fps']) if low and steadiness else None
        off_low = off * min(steadiness, off_low / row['native_fps']) if off_low and steadiness else None
    return {
        'id': 'rt', 'label': 'RT 켬 · 테스트 설정', 'supported': True, 'game_supported': True,
        'generated': False, 'upscaling': 'native',
        'avg_fps': round(on, 1), 'render_fps': round(on, 1), 'rt_off_fps': round(off, 1),
        'low1_fps': round(min(low, on), 1) if low else None,
        'rt_off_low1_fps': round(min(off_low, off), 1) if off_low else None,
        'method': 'mode_measurement' if same_cpu else 'mode_calibrated_estimate',
        'confidence': 'medium' if same_cpu else 'low',
        'source_url': data.get('source_url'), 'preset_label': row['preset_label'], 'note': data.get('conditions'),
        'reference_gpu': row.get('gpu_model'), 'reference_cpu': row['cpu_id'], 'reference_resolution': row['resolution'],
        'calibration_basis': (None if same_cpu
                              else '같은 GPU의 RT 전후 실측에 선택한 CPU의 기본 FPS 추정을 반영했습니다.'),
    }
