"""Condition-specific hardware comparisons, with an explicit model fallback.

An aggregate FPS observation cannot identify separate CPU and GPU execution
times. Controlled comparisons report the gap to the best *tested* alternative;
they do not turn that alternative into a theoretical hardware ceiling. Without
both comparison axes, use the existing capacity estimates with an overlapping
pipeline model, and retain low confidence. Percentages are never utilization.
"""
from __future__ import annotations

from statistics import median
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from ..common.numbers import positive_number

Part = Mapping[str, Any]
Row = Dict[str, Any]
Evidence = Mapping[str, Any]
Bottleneck = Dict[str, Any]


def _percent(current: float, reference: float) -> float:
    return round(100 * max(0.0, 1 - current / max(current, reference)), 1)


def _losses(cpu: float, gpu: float) -> Bottleneck:
    """Describe what each part costs, in percent of the frame rate that a better one would allow."""
    # A five-point decision margin avoids labelling tiny/noisy differences.
    # This is a display tolerance, not a measured or statistical threshold.
    limiter = 'balanced' if abs(cpu - gpu) <= 5 else 'cpu' if cpu > gpu else 'gpu'
    return {'cpu_percent': cpu, 'gpu_percent': gpu, 'percent': max(cpu, gpu),
            'cpu_penalty_pct': cpu, 'gpu_penalty_pct': gpu, 'limiting_component': limiter}


def frame_time_balance(cpu_ceiling: Any, gpu_ceiling: Any) -> Bottleneck:
    """Compare the frame rates that the processor and the card allow on their own."""
    cpu, gpu = positive_number(cpu_ceiling), positive_number(gpu_ceiling)
    result = {
        'estimated': True, 'method': 'frame_time_model', 'confidence': 'low',
        'cpu_fps_ceiling': cpu, 'gpu_fps_ceiling': gpu,
        'cpu_frame_time_ms': round(1000 / cpu, 2) if cpu else None,
        'gpu_frame_time_ms': round(1000 / gpu, 2) if gpu else None,
        'cpu_percent': None, 'gpu_percent': None, 'percent': None,
        'cpu_penalty_pct': None, 'gpu_penalty_pct': None, 'limiting_component': 'unknown',
        'note': '게임별 처리 상한 모델 추정이며 실제 사용률이나 실측 병목률이 아닙니다.',
    }
    if cpu and gpu:
        # CPU and GPU normally overlap. Equal estimated service times do not
        # imply that both components lose 1 - 2**(-1/4) of their performance.
        throughput = min(cpu, gpu)
        result.update(_losses(_percent(throughput, gpu), _percent(throughput, cpu)))
    return result


def _same_test(rows: Iterable[Row], game: str, resolution: Any, preset: str, evidence: Evidence) -> List[Row]:
    """Return the native measurements that differ from the one of the evidence at most in their parts."""
    wanted = {
        'game': game, 'resolution': str(resolution), 'preset': preset,
        'source_url': evidence.get('source_url'), 'published_at': evidence.get('published_at'),
        'preset_label': evidence.get('reference_preset'), 'game_version': evidence.get('game_version', ''),
        'workload_note': evidence.get('workload_note', ''), 'reference_ram': evidence.get('reference_ram', ''),
    }
    if not wanted['source_url'] or not wanted['preset_label']:
        return []
    return [row for row in rows if all(row.get(key, '') == value for key, value in wanted.items())
            and row.get('ray_tracing') is False and row.get('frame_generation') is False
            and row.get('upscaling') == 'native' and positive_number(row.get('avg_fps'))]


def _best_tested(rows: Iterable[Row], component: str, selected: Any) -> Optional[Dict[str, Any]]:
    """Return the fastest of several tested parts, or None if there was only one."""
    samples: Dict[str, List[float]] = {}
    for row in rows:
        samples.setdefault(row[f'{component}_id'], []).append(row['avg_fps'])
    if len(samples) < 2:
        return None
    values = {identifier: median(found) for identifier, found in samples.items()}
    best = max(values, key=lambda identifier: (values[identifier], identifier == selected, identifier))
    return {'reference_id': best, 'reference_fps': values[best], 'tested_alternatives': len(values) - 1}


def _matched_comparison(gpu: Part, cpu: Part, game: str, resolution: Any, preset: str, average: float, evidence: Evidence,
                        rows: Sequence[Row], catalogs: Mapping[str, Sequence[Part]]) -> Optional[Bottleneck]:
    """Compare a measured build with others of the same test, if both parts were exchanged on their own there."""
    if evidence.get('method') != 'measured_benchmark' or evidence.get('ram_capacity_match') is False:
        return None
    gpu_id, cpu_id = (part.get('performance_ref_id') or part.get('id') for part in (gpu, cpu))
    peers = _same_test(rows, game, resolution, preset, evidence)
    measured = [row for row in peers if (row.get('cpu_id'), row.get('gpu_id')) == (cpu_id, gpu_id)]
    if not measured:
        return None
    observed = median(row['avg_fps'] for row in measured)
    if abs(observed - average) > .11:
        return None  # A memory/preset adjustment is not this measured configuration.
    peers = [row for row in peers if row.get('reference_ram_gb') == measured[0].get('reference_ram_gb')]
    # Driver overhead can depend on CPU + GPU vendor, so a Radeon/GeForce
    # switch is not an isolated GPU capacity comparison.
    vendors = {part['id']: part.get('vendor') for part in catalogs.get('gpu', ())}
    vendor = vendors.get(gpu_id, gpu.get('vendor'))
    best_cpu = _best_tested((row for row in peers if row.get('gpu_id') == gpu_id), 'cpu', cpu_id)
    best_gpu = _best_tested((row for row in peers if row.get('cpu_id') == cpu_id and vendor
                             and vendors.get(row.get('gpu_id')) == vendor), 'gpu', gpu_id)
    if best_cpu is None or best_gpu is None:
        return None
    cpu_reference, gpu_reference = (max(observed, best['reference_fps']) for best in (best_cpu, best_gpu))
    return {
        'estimated': True, 'method': 'matched_hardware_comparison',
        'confidence': 'low' if evidence.get('reference_ram', '') in ('', 'not reported') else 'medium',
        **_losses(_percent(observed, cpu_reference), _percent(observed, gpu_reference)),
        'cpu_fps_ceiling': None, 'gpu_fps_ceiling': None, 'cpu_frame_time_ms': None, 'gpu_frame_time_ms': None,
        'cpu_reference_fps': cpu_reference, 'gpu_reference_fps': gpu_reference, 'observed_fps': observed,
        'comparisons': {'cpu': best_cpu, 'gpu': best_gpu}, 'source_url': evidence['source_url'],
        'note': '동일 테스트에서 해당 부품만 바꾼 최상위 실측 대비 차이입니다. '
                'CPU·메모리 플랫폼 효과를 포함하며 이론적 상한이나 실제 사용률이 아닙니다.',
    }


def estimate_bottleneck(gpu: Part, cpu: Part, game: str, resolution: Any, preset: str, average: float, evidence: Evidence,
                        rows: Sequence[Row], catalogs: Mapping[str, Sequence[Part]], *,
                        frame_cap: Optional[float] = None) -> Bottleneck:
    """Tell which part holds the frame rate back, from a controlled test where there is one."""
    result = _matched_comparison(gpu, cpu, game, resolution, preset, average, evidence, rows, catalogs)
    if result is None:
        model = evidence.get('bottleneck') or {}
        # The observed throughput is a lower bound on either stage's capacity.
        ceilings = (positive_number(model.get(key)) for key in ('cpu_fps_ceiling', 'gpu_fps_ceiling'))
        result = frame_time_balance(*(ceiling and max(ceiling, average) for ceiling in ceilings))
    cap = positive_number(frame_cap)
    if cap and average >= cap:
        return {**result, 'uncapped': result, 'frame_cap': cap, **_losses(0.0, 0.0), 'limiting_component': 'frame_cap',
                'note': '게임의 FPS 상한에 도달해 표시 성능을 제한합니다.'}
    return result
