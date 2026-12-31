"""Transfer only paired native observations from the same review/test workload.

These ratios are estimates for a different configuration, never new measurements.
For an intermediate resolution, prefer the target GPU's own frame-time curve.
Nearby GPUs receive more weight; a weighted median limits one unusual SKU's
influence without discarding or rewriting the source observation.
"""
from __future__ import annotations

import math
from operator import itemgetter
from typing import Any, Dict, Iterable, List, Mapping, NamedTuple, Optional, Tuple

from ..common.numbers import positive_number

Part = Mapping[str, Any]
Row = Dict[str, Any]
Transfer = Dict[str, Any]

_CONTEXT = ('game', 'source_url', 'published_at', 'game_version', 'workload_note', 'preset', 'preset_label',
            'reference_ram', 'reference_ram_gb')
_ANCHOR_FIELDS = ('gpu_id', 'cpu_id', 'resolution', 'avg_fps', 'low1_fps', 'source_url')
_MOST_PAIRS = 3


class Curve(NamedTuple):
    """What a card reaches that was not tested, from the next slower and the next faster one that were."""
    fps: float
    low1_fps: Optional[float]
    between: Tuple[Row, Row]


def review_context(row: Row) -> Tuple[Any, ...]:
    """Identify a test. Never pool different reviews, memory, game versions, scenes or presets."""
    return tuple(row.get(key, '') for key in _CONTEXT)


def gpu_performance(gpu: Part, resolution: str) -> Optional[float]:
    return positive_number(gpu.get(f'perf_{resolution}'))


def interpolated_gpu_observation(anchor: Row, performance: Optional[float], rows: Iterable[Row],
                                 gpu_index: Mapping[str, Part]) -> Optional[Curve]:
    """Interpolate only inside a measured, same-review/game/preset curve."""
    if performance is None:
        return None
    context, resolution = review_context(anchor), anchor['resolution']
    slower, faster = [], []
    for row in rows:
        if row['resolution'] != resolution or row['cpu_id'] != anchor['cpu_id'] or review_context(row) != context:
            continue
        tested = gpu_performance(gpu_index.get(row['gpu_id'], {}), resolution)
        if tested and tested != performance:
            (slower if tested < performance else faster).append((tested, row))
    if not slower or not faster:
        return None
    (lower, before), (upper, after) = max(slower, key=itemgetter(0)), min(faster, key=itemgetter(0))
    fraction = math.log(performance / lower) / math.log(upper / lower)

    def between(field: str) -> float:
        return math.exp(math.log(before[field]) * (1 - fraction) + math.log(after[field]) * fraction)

    # The 1% lows are interpolated independently of the averages.
    has_lows = before.get('low1_fps') and after.get('low1_fps')
    return Curve(between('avg_fps'), between('low1_fps') if has_lows else None, (before, after))


def paired_transfer(anchor: Row, axis: str, target: str, rows: Iterable[Row], gpu_index: Mapping[str, Part],
                    target_gpu: Part) -> Optional[Transfer]:
    """Return the observed ratios of two processors (`cpu_id`) or resolutions, or None without comparable pairs."""
    if anchor[axis] == target:
        return None
    curve = _resolution_curve(anchor, target, rows, target_gpu) if axis == 'resolution' else None
    return curve or _ratio_of_similar_cards(anchor, axis, target, rows, gpu_index, target_gpu)


def _resolution_curve(anchor: Row, target: str, rows: Iterable[Row], target_gpu: Part) -> Optional[Transfer]:
    """Interpolate frame time against pixel count, never extrapolate.

    The fixed overhead plus per-pixel cost model stays between two observed
    endpoints. An inverted average-FPS curve cannot establish that cost, so
    retain the existing paired-GPU fallback. All supported resolutions are 16:9.
    """
    if anchor['gpu_id'] != target_gpu['id']:
        return None
    context, height = review_context(anchor), int(target)
    peers = [row for row in rows if row['gpu_id'] == anchor['gpu_id'] and row['cpu_id'] == anchor['cpu_id']
             and review_context(row) == context]
    lower = [row for row in peers if int(row['resolution']) < height]
    upper = [row for row in peers if int(row['resolution']) > height]
    if not lower or not upper:
        return None
    before = max(lower, key=lambda row: int(row['resolution']))
    after = min(upper, key=lambda row: int(row['resolution']))
    if before['avg_fps'] < after['avg_fps']:
        return None
    smaller, larger = int(before['resolution']) ** 2, int(after['resolution']) ** 2
    fraction = (height ** 2 - smaller) / (larger - smaller)

    def ratio(field: str) -> float:
        return 1 / ((1 - fraction) / before[field] + fraction / after[field]) / anchor[field]

    has_lows = (before.get('low1_fps') and after.get('low1_fps') and anchor.get('low1_fps')
                and before['low1_fps'] >= after['low1_fps'])
    return {
        'ratio': ratio('avg_fps'), 'low_ratio': ratio('low1_fps') if has_lows else None,
        'axis': 'resolution', 'pairs': [], 'method': 'resolution_frame_time_interpolation', 'target_resolution': target,
        'anchors': [{key: row.get(key) for key in _ANCHOR_FIELDS} for row in (before, after)],
    }


def _ratio_of_similar_cards(anchor: Row, axis: str, target: str, rows: Iterable[Row], gpu_index: Mapping[str, Part],
                            target_gpu: Part) -> Optional[Transfer]:
    """Return what the change made on the cards that were tested with both, mostly on those closest to the target."""
    performance = gpu_performance(target_gpu, anchor['resolution'])
    if performance is None:
        return None
    context = review_context(anchor)
    fixed = 'resolution' if axis == 'cpu_id' else 'cpu_id'
    before: Dict[str, Row] = {}
    after: Dict[str, Row] = {}
    for row in rows:
        # The context takes longest to compare, so it comes last.
        if row[fixed] == anchor[fixed] and row[axis] in (anchor[axis], target) and review_context(row) == context:
            (before if row[axis] == anchor[axis] else after)[row['gpu_id']] = row
    distances = []
    for gpu_id in before.keys() & after.keys():
        tested = gpu_performance(gpu_index.get(gpu_id, {}), anchor['resolution'])
        if tested:
            distances.append((abs(math.log(tested / performance)), gpu_id))
    if not distances:
        return None
    ratios: List[Tuple[float, float]] = []
    lows: List[Tuple[float, float]] = []
    pairs = []
    for distance, gpu_id in sorted(distances)[:_MOST_PAIRS]:
        first, second, weight = before[gpu_id], after[gpu_id], 1 / (.15 + distance)
        ratios.append((second['avg_fps'] / first['avg_fps'], weight))
        if first.get('low1_fps') and second.get('low1_fps'):
            lows.append((second['low1_fps'] / first['low1_fps'], weight))
        pairs.append({'gpu_id': gpu_id, 'source_url': first['source_url'],
                      'source_value': first[axis], 'target_value': second[axis],
                      'source_fps': first['avg_fps'], 'target_fps': second['avg_fps']})
    return {'ratio': _weighted_median(ratios), 'low_ratio': _weighted_median(lows) if lows else None,
            'axis': axis, 'pairs': pairs}


def _weighted_median(values: List[Tuple[float, float]]) -> float:
    ordered = sorted(values)
    middle = sum(weight for _, weight in ordered) / 2
    cumulative = 0.0
    for value, weight in ordered:
        cumulative += weight
        if cumulative >= middle:
            break
    return value
