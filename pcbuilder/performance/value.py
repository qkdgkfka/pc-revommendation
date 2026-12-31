"""How well frame rates meet the display that they are for, and what they cost."""
from __future__ import annotations

from typing import Any, Dict

from ..common.numbers import safe_float


def fps_capacity_label(average_fps: Any, low1_fps: Any, target_fps: Any, target_low1_fps: Any) -> str:
    """Describe target coverage separately from price efficiency.

    A build that clears the requested refresh target should never be marked
    insufficient just because its raw FPS-per-won ratio is modest.
    """
    average = safe_float(average_fps, 0.0)
    low1 = safe_float(low1_fps, 0.0)
    target = safe_float(target_fps, 0.0)
    low_target = safe_float(target_low1_fps, 0.0)
    if average <= 0 or target <= 0:
        return '측정 대기'

    average_coverage = average / target
    if low1_fps is None:
        return ('평균 목표 충족' if average_coverage >= 1 else '평균 목표 미달') + ' · 1% Low 자료 없음'
    low1_coverage = low1 / low_target if low_target > 0 else average_coverage
    if average_coverage >= 1.20 and low1_coverage >= 1.0:
        return '목표 성능 여유'
    if average_coverage >= 1.0 and low1_coverage >= 0.88:
        return '목표 성능 충족'
    if average_coverage >= 0.85:
        return '거의 충족'
    if average_coverage >= 0.60:
        return '다소 부족'
    return '매우 부족'


def value_metrics(fps: Any, price: Any, target_fps: Any = 0.0, low1_fps: Any = 0.0,
                  target_low1_fps: Any = 0.0) -> Dict[str, Any]:
    """Return cost efficiency and requested-performance coverage independently."""
    average = safe_float(fps, 0.0)
    total_price = safe_float(price, 0.0)
    target = safe_float(target_fps, 0.0)
    low_target = safe_float(target_low1_fps, 0.0)
    measurable = average > 0 and total_price > 0
    fps_per_1000 = average / max(1.0, total_price / 1000.0) if measurable else 0.0
    low1_coverage = safe_float(low1_fps, 0.0) / low_target if low_target > 0 else 0.0
    return {
        'fps_per_1000krw': round(fps_per_1000, 4),
        'price_per_frame_krw': round(total_price / average, 2) if measurable else None,
        'score': round(fps_per_1000 * 100.0, 1),
        'target_fps': round(target, 1),
        'target_low1_fps': round(low_target, 1),
        'target_coverage': round(average / target if target > 0 else 0.0, 3),
        'low1_target_coverage': round(low1_coverage, 3) if low1_fps is not None else None,
        'capacity_label': fps_capacity_label(average, low1_fps, target, low_target),
    }


def value_label(value_score: float) -> str:
    for minimum, label in ((9.0, '최상 가성비'), (7.0, '좋은 가성비'), (5.0, '적정'), (3.0, '다소 부족')):
        if value_score >= minimum:
            return label
    return '매우 부족'
