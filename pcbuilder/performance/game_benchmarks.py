"""Measured native game FPS with explicit, bounded hardware interpolation.

Only snapshot rows are measurements. CPU/GPU ceilings and interpolation are
estimates: a review's fastest observation gives a lower bound on that test CPU's
ceiling, and the game profile supplies an explicitly reported headroom allowance.
A calibrated smooth frame-time maximum preserves the source observation while
making GPU upgrades saturate at the estimated CPU limit. Uncertainty allowances
are not statistical confidence intervals.
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from ..common.numbers import positive_number
from .benchmark_interpolation import Curve, gpu_performance, interpolated_gpu_observation, paired_transfer
from .measurements import load_measurements, Measurements, PRESET_ORDER, reference_ram_capacity, RESOLUTIONS

Part = Dict[str, Any]
Row = Dict[str, Any]
Evidence = Dict[str, Any]

USUAL_RAM_GB = 16.0
_USUAL_TEST_RAM_GB = 32
_CPU_QUALITY = {'low': 1.10, 'medium': 1.04, 'high': 1.0, 'ultra': .96}
_FRAME_POWER = 4.0


class _Target(NamedTuple):
    """The configuration that is asked for."""
    gpu: Part
    cpu: Part
    ram_gb: float
    game: str
    resolution: str
    preset: str


class _Same(NamedTuple):
    """What a measurement and the wanted configuration have in common."""
    gpu: bool
    cpu: bool
    resolution: bool
    preset: bool


def _compare(row: Row, target: _Target) -> _Same:
    return _Same(row['gpu_id'] == target.gpu['id'], row['cpu_id'] == target.cpu['id'],
                 row['resolution'] == target.resolution, row['preset'] == target.preset)


def estimate_from_measurements(gpu: Part, cpu: Part, ram: Part, game: str, resolution: Any, preset: str,
                               profile: Mapping[str, Any], catalogs: Mapping[str, Sequence[Part]],
                               ) -> Optional[Tuple[float, Optional[float], Evidence]]:
    """Return the average, the 1% low and what they are based on, or None without a comparable review."""
    resolution = str(resolution)
    if resolution not in RESOLUTIONS or preset not in PRESET_ORDER:
        return None
    tests = Measurements(load_measurements(), catalogs)
    known_gpu, known_cpu = _known_part(gpu, tests.gpus), _known_part(cpu, tests.cpus)
    if not known_gpu or not known_cpu:
        return None
    target = _Target(known_gpu, known_cpu, positive_number(ram.get('gb')) or USUAL_RAM_GB, game, resolution, preset)
    closest = tests.closest(game, known_gpu['id'], known_cpu['id'], resolution, preset)
    if closest is None:
        return None
    row, rows = closest
    cpu_weight = min(.90, max(.05, positive_number(profile.get('cpu_weight')) or .24))
    estimate = _estimate_average(row, rows, tests, target, cpu_weight)
    if estimate is None:
        return None
    # A measurement already includes its test system's memory constraint.
    # Apply only the relative capacity difference, never the penalty twice.
    tested_ram, ram_hungry = reference_ram_capacity(row), profile.get('ram_hungry')
    ram_scale = (ram_capacity_factor(target.ram_gb, ram_hungry)
                 / ram_capacity_factor(tested_ram or _USUAL_TEST_RAM_GB, ram_hungry))
    measured = all(_compare(row, target)) and ram_scale == 1.0
    average = estimate.measured if measured else estimate.fps * ram_scale
    low, low_evidence = _estimate_low(tests, target, average)
    evidence = _describe(row, tests.gpus, target, estimate, average, measured, tested_ram)
    evidence['notes'] = _notes(row, target, estimate, ram_scale, tested_ram, low_evidence)
    return round(average, 1), low, {**evidence, **low_evidence}


def _known_part(part: Part, index: Mapping[str, Part]) -> Optional[Part]:
    """Return the chip of a product: its own price or cooler is not an independent benchmark."""
    reference = part.get('performance_ref_id')
    found = index.get(reference) if reference else index.get(part.get('id'), part)
    return found if found and found.get('id') else None


def ram_capacity_factor(capacity: float, ram_hungry: Any) -> float:
    """Return what too little memory costs. The measurements were made with 32GB or more."""
    if capacity <= 8:
        return .85
    if capacity < 16:
        return .94
    return .98 if capacity < 32 and ram_hungry else 1.0

# ---------------------------------------------------------------- the average


class _ProcessorTest(NamedTuple):
    """What the fastest observation of a test tells about the frame rate that its processor allows."""
    row: Row
    resolution_scale: float
    reached: float  # The part of its ceiling that the processor is assumed to have reached.

    @property
    def ceiling(self) -> float:
        return float(self.row['avg_fps']) * self.resolution_scale / self.reached


class _Average(NamedTuple):
    """The estimated average, with the limits of both parts and what they were derived from."""
    measured: float  # The nearest observation, or the point between two of them.
    fps: float
    gpu_ceiling: float
    cpu_ceiling: float
    cpu_ratio: float  # The speed of the processor, relative to the tested one.
    processor: _ProcessorTest
    curve: Optional[Curve]
    resolution_transfer: Optional[Evidence]
    cpu_transfer: Optional[Evidence]


def quality_factor(preset: str, cpu_weight: float) -> float:
    # Extrapolation only: never changes a stored source preset or its FPS.
    cpu_bound = cpu_weight >= .42
    return {'low': 1.22 if cpu_bound else 1.38, 'medium': 1.12 if cpu_bound else 1.20, 'ultra': .83}.get(preset, 1.0)


def _smooth_limit(gpu_fps: float, cpu_fps: float) -> float:
    lower, higher = min(gpu_fps, cpu_fps), max(gpu_fps, cpu_fps)
    return lower / (1.0 + (lower / higher) ** _FRAME_POWER) ** (1.0 / _FRAME_POWER)


def _ceiling_behind(fps: float, share: float) -> float:
    """Return the limit of one part, given the frame rate and which share of the other part's limit that is."""
    return fps / (1.0 - share ** _FRAME_POWER) ** (1.0 / _FRAME_POWER)


def _processor_test(row: Row, tests: Measurements, cpu_weight: float) -> _ProcessorTest:
    # A GPU-limited 4K result is not a CPU limit. Normalize its pixel workload
    # before inferring CPU headroom, retaining the measured FPS as the GPU
    # calibration point. This is an estimate, not a measured CPU benchmark.
    fastest = tests.fastest(row)
    gpu = tests.gpus.get(fastest['gpu_id'], tests.gpus[row['gpu_id']])
    tested, full_hd = gpu_performance(gpu, fastest['resolution']), gpu_performance(gpu, '1080')
    scale = max(1.0, full_hd / tested) if tested and full_hd else 1.0
    return _ProcessorTest(fastest, scale, .65 + .30 * cpu_weight)


def _estimate_average(row: Row, rows: Sequence[Row], tests: Measurements, target: _Target,
                      cpu_weight: float) -> Optional[_Average]:
    """Carry the nearest measurement over to the wanted parts, resolution and preset."""
    tested_gpu, tested_cpu = tests.gpus[row['gpu_id']], positive_number(tests.cpus[row['cpu_id']].get('perf'))
    performance, cpu_performance = gpu_performance(target.gpu, target.resolution), positive_number(target.cpu.get('perf'))
    if None in (performance, gpu_performance(tested_gpu, row['resolution']), cpu_performance, tested_cpu):
        return None
    processor, cpu_ratio = _processor_test(row, tests, cpu_weight), cpu_performance / tested_cpu
    measured, processor_ceiling = float(row['avg_fps']), processor.ceiling

    curve = None
    if row['gpu_id'] != target.gpu['id']:
        curve = interpolated_gpu_observation(row, gpu_performance(target.gpu, row['resolution']), rows, tests.gpus)
        measured = curve.fps if curve else measured
    resolution_transfer = paired_transfer(row, 'resolution', target.resolution, rows, tests.gpus, target.gpu)
    if resolution_transfer:
        measured *= resolution_transfer['ratio']
        processor_ceiling = max(processor_ceiling, measured / processor.reached)
    reference_performance = gpu_performance(target.gpu if curve else tested_gpu,
                                            target.resolution if resolution_transfer else row['resolution'])
    if reference_performance is None:
        return None

    gpu_scale = performance / reference_performance
    gpu_scale *= quality_factor(target.preset, cpu_weight) / quality_factor(row['preset'], cpu_weight)
    gpu_ceiling = _ceiling_behind(measured, measured / processor_ceiling) * gpu_scale
    cpu_ceiling = processor_ceiling * cpu_ratio * _CPU_QUALITY[target.preset] / _CPU_QUALITY[row['preset']]
    fps = _smooth_limit(gpu_ceiling, cpu_ceiling)
    cpu_transfer = paired_transfer(dict(row, resolution=target.resolution), 'cpu_id', target.cpu['id'], rows,
                                   tests.gpus, target.gpu)
    if cpu_transfer:
        tested_ceiling = processor_ceiling * _CPU_QUALITY[target.preset] / _CPU_QUALITY[row['preset']]
        fps = min(gpu_ceiling, _smooth_limit(gpu_ceiling, tested_ceiling) * cpu_transfer['ratio'])
        # Infer a ceiling consistent with the paired estimate; it remains a model.
        cpu_ceiling = _ceiling_behind(fps, min(1 - 1e-9, fps / gpu_ceiling))
    return _Average(measured, fps, gpu_ceiling, cpu_ceiling, cpu_ratio, processor, curve, resolution_transfer, cpu_transfer)

# ---------------------------------------------------------------- the 1% low


_NO_LOW = {'low1_method': 'unavailable', 'low1_estimated': True, 'low1_confidence': 'unavailable', 'low1_range': None,
           'low1_unavailable_reason': '해당 게임의 검증된 1% Low 실측 자료가 없습니다'}
_LOW_ALLOWANCE = {'high': .10, 'medium': .25, 'low': .50}


def _estimate_low(tests: Measurements, target: _Target, average: float) -> Tuple[Optional[float], Evidence]:
    """Predict the tail independently; never manufacture it from a fixed ratio.

    Matched observations and within-review interpolation take precedence. For
    unsupported changes, carry the measured excess tail frame time forward.
    This assumes the excess is CPU/workload-sensitive and is explicitly a low
    confidence extrapolation, not a measured result or a statistical interval.
    """
    closest = tests.closest(target.game, target.gpu['id'], target.cpu['id'], target.resolution, target.preset, with_low=True)
    if closest is None:
        return None, dict(_NO_LOW)
    row, rows = closest
    same = _compare(row, target)
    tested_average, low, transfers, unresolved = _transfer_low(row, rows, tests.gpus, target, same)
    if unresolved:
        # Preserve observed tail overhead in milliseconds instead of boosting
        # the low by the average-FPS multiplier when lowering graphic settings.
        excess_ms = max(0.0, 1000 / low - 1000 / tested_average)
        if not same.cpu and not any(transfer['axis'] == 'cpu_id' for transfer in transfers):
            tested_cpu = positive_number(tests.cpus[row['cpu_id']].get('perf')) or 1
            excess_ms *= tested_cpu / (positive_number(target.cpu.get('perf')) or 1)
        low = 1000 / (1000 / average + excess_ms)
    if low > average:
        unresolved.append('평균 FPS와 1% Low 출처의 테스트 장면 차이로 평균 이하 상한 적용')
    measured = all(same) and not unresolved
    confidence = ('high' if measured and reference_ram_capacity(row) == target.ram_gb
                  else 'low' if unresolved else 'medium')
    allowance = _LOW_ALLOWANCE[confidence]
    return round(min(average, low), 1), {
        'low1_method': 'measured' if measured else 'interpolated',
        'low1_estimated': not measured, 'low1_confidence': confidence,
        'low1_range': {'min': round(min(average, low) * (1 - allowance), 1),
                       'max': round(min(average, low * (1 + allowance)), 1)},
        'low1_range_method': 'heuristic_allowance_not_statistical_interval',
        'low1_source_url': row['source_url'], 'low1_source_title': row['source_title'],
        'low1_reference_preset': row['preset_label'], 'low1_reference_resolution': row['resolution'],
        'low1_reference_fps': row['low1_fps'], 'low1_reference_avg_fps': row['avg_fps'],
        'low1_metric': row.get('low_metric', 'reported_1_percent_low'),
        'low1_calculation': ('measured' if measured else 'measured_excess_frame_time' if unresolved
                             else 'independent_measured_low_interpolation'),
        'low1_assumptions': unresolved, 'low1_paired_transfers': transfers,
        'low1_unavailable_reason': '',
    }


def _transfer_low(row: Row, rows: Sequence[Row], gpus: Mapping[str, Part], target: _Target,
                  same: _Same) -> Tuple[float, float, List[Evidence], List[str]]:
    """Carry a measured average and 1% low over, as far as the other measurements of the review allow.

    Also return the comparisons that were used, and the changes that nothing covers.
    """
    average, low = row['avg_fps'], row['low1_fps']
    transfers: List[Evidence] = []
    unresolved: List[str] = []
    if not same.gpu:
        curve = interpolated_gpu_observation(row, gpu_performance(target.gpu, row['resolution']), rows, gpus)
        if curve:
            average, low = curve.fps, curve.low1_fps
        else:
            unresolved.append('GPU 실측 범위 밖')
    for axis, unchanged, anchor, wanted, missing in (
            ('resolution', same.resolution, row, target.resolution, '해상도 실측 보간 자료 없음'),
            ('cpu_id', same.cpu, dict(row, resolution=target.resolution), target.cpu['id'], 'CPU별 1% Low 실측 자료 없음')):
        if unchanged:
            continue
        transfer = paired_transfer(anchor, axis, wanted, rows, gpus, target.gpu)
        if transfer and transfer['low_ratio']:
            average *= transfer['ratio']
            low *= transfer['low_ratio']
            transfers.append(transfer)
        else:
            unresolved.append(missing)
    if not same.preset:
        unresolved.append('옵션별 1% Low 실측 자료 없음')
    return average, low, transfers, unresolved

# ---------------------------------------------------------------- what an estimate is based on


def _describe(row: Row, gpus: Mapping[str, Part], target: _Target, estimate: _Average, average: float, measured: bool,
              tested_ram: Optional[float]) -> Evidence:
    same = _compare(row, target)
    same_ram = None if tested_ram is None else tested_ram == target.ram_gb
    weak_cpu = estimate.cpu_ratio < .6
    if measured and same_ram:
        confidence, uncertainty = 'high', .10
    else:
        confidence = 'medium' if same.gpu and same.resolution and same.preset and not weak_cpu else 'low'
        uncertainty = min(.50, .18 + (0 if same.gpu else .12) + (0 if same.resolution else .10) + (.08 if weak_cpu else 0))
    return {
        'method': 'measured_benchmark' if measured else 'benchmark_calibrated', 'confidence': confidence,
        'range': {'min': round(average * (1 - uncertainty), 1), 'max': round(average * (1 + uncertainty), 1)},
        'range_method': 'heuristic_allowance_not_statistical_interval',
        'conditions': f'{row["resolution"]}p · {row["preset_label"]} · Native · RT/프레임 생성 OFF',
        'source_url': row['source_url'], 'source_title': row['source_title'], 'chart_url': row.get('chart_url', ''),
        'published_at': row['published_at'], 'collected_at': row['collected_at'],
        'workload_note': row.get('workload_note', ''), 'game_version': row.get('game_version', ''),
        'reference_gpu': gpus[row['gpu_id']].get('name', row['gpu_id']), 'reference_cpu': row['reference_cpu'],
        'reference_preset': row['preset_label'], 'reference_resolution': row['resolution'],
        'reference_avg_fps': row['avg_fps'], 'reference_low1_fps': row.get('low1_fps'),
        'reference_ram': row.get('reference_ram', 'not reported'),
        'reference_ram_gb': tested_ram, 'ram_capacity_match': same_ram,
        'paired_transfers': [transfer for transfer in (estimate.resolution_transfer, estimate.cpu_transfer) if transfer],
        'gpu_interpolation': [{key: peer[key] for key in ('gpu_id', 'avg_fps', 'source_url')}
                              for peer in (estimate.curve.between if estimate.curve else ())],
        'bottleneck': _bottleneck(estimate),
    }


def _bottleneck(estimate: _Average) -> Evidence:
    gpu, cpu, processor = estimate.gpu_ceiling, estimate.cpu_ceiling, estimate.processor
    return {
        'estimated': True, 'method': 'benchmark_calibrated_frame_time_limit',
        'limiting_component': 'cpu' if cpu < gpu * .9 else 'gpu' if gpu < cpu * .9 else 'balanced',
        'cpu_fps_ceiling': round(cpu, 1), 'gpu_fps_ceiling': round(gpu, 1),
        'cpu_frame_time_ms': round(1000.0 / cpu, 2), 'gpu_frame_time_ms': round(1000.0 / gpu, 2),
        'cpu_penalty_pct': round(100.0 * max(0.0, 1.0 - estimate.fps / gpu), 1),
        'reference_observed_fps': processor.row['avg_fps'],
        'reference_observed_resolution': processor.row['resolution'],
        'reference_observed_gpu_id': processor.row['gpu_id'],
        'reference_resolution_scale': round(processor.resolution_scale, 3),
        'assumed_cpu_headroom_factor': round(1.0 / processor.reached, 3),
        'note': '선택한 게임·해상도·옵션의 추정입니다. CPU 제한율은 추정 GPU 상한 대비 감소량이며 범용 병목 퍼센트가 아닙니다.',
    }


def _notes(row: Row, target: _Target, estimate: _Average, ram_scale: float, tested_ram: Optional[float],
           low_evidence: Evidence) -> List[str]:
    """Say how the estimate differs from the measurement that it is based on."""
    same = _compare(row, target)
    notes = [row['workload_note']] if row.get('workload_note') else []
    if any(token in row['preset_label'].lower() for token in ('custom', 'competitive', 'article settings')):
        notes.append('테스트 고유의 그래픽 설정 기준이며 일반 프리셋과 차이가 있을 수 있습니다')
    if not same.gpu:
        notes.append('같은 게임·설정의 인접 GPU 실측 사이에서 보간' if estimate.curve else 'GPU 성능 지수로 보정')
    if not same.cpu:
        notes.append('같은 테스트·게임·설정의 CPU별 실측 비율로 보정' if estimate.cpu_transfer
                     else '테스트 CPU 대비 처리 성능과 게임별 부하로 보정')
    if not same.resolution:
        transfer = estimate.resolution_transfer
        notes.append('다른 해상도의 측정치를 성능 지수로 보정' if not transfer
                     else '동일 GPU·CPU·테스트·설정의 두 해상도 실측 사이에서 픽셀 수에 따른 프레임 처리 시간을 보간'
                     if transfer.get('method') == 'resolution_frame_time_interpolation'
                     else '같은 테스트·게임·설정의 해상도별 실측 비율로 보정')
    if not same.preset:
        notes.append(f'원본 {row["preset_label"]} 프리셋에서 옵션 배율로 추정')
    if ram_scale != 1:
        notes.append('테스트 메모리 대비 용량 차이를 모델로 보정')
    if tested_ram is None:
        notes.append('테스트 RAM 용량이 확인되지 않아 선택한 메모리와 동일한 테스트 조건인지 확인할 수 없습니다')
    elif tested_ram != target.ram_gb:
        notes.append(f'테스트 RAM {tested_ram:g}GB와 선택한 {target.ram_gb:g}GB가 다릅니다. '
                     '동일 CPU·GPU의 실측 참고값이며 메모리 차이의 영향은 검증되지 않았습니다')
    if low_evidence['low1_estimated']:
        notes.append(low_evidence['low1_unavailable_reason'] or '1% Low는 실측 자료를 별도로 보간·보정한 추정치')
    if low_evidence.get('low1_calculation') == 'measured_excess_frame_time':
        notes.append('1% Low는 실측에서 관측된 추가 프레임 지연을 유지하는 모델 추정이며 '
                     '옵션·CPU 변경 효과는 실측 검증되지 않았습니다')
    if estimate.processor.resolution_scale > 1.0:
        notes.append('고해상도 측정의 GPU 부하를 보정해 CPU 여유를 추정')
    return [*notes, '병목률은 게임 실측 기준의 모델 추정이며 별도 CPU 벤치마크 실측값이 아닙니다',
            '패치·테스트 장면·메모리·드라이버 차이에 따라 실제 FPS가 달라집니다']
