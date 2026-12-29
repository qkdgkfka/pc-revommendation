"""What a build costs, and what it delivers for that price."""
from __future__ import annotations

from typing import Any, Dict

from product_metadata import safe_float, safe_int
from recommendation_policy import budget_fit_score

from . import quote_rules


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


def recompute_plan_total(plan: Dict[str, Any]) -> None:
    """Derive everything that depends on the prices of the selected parts."""
    parts = {kind: part for kind, part in (plan.get('parts') or {}).items() if isinstance(part, dict)}
    total = sum(safe_int(part.get('price'), 0) for part in parts.values())
    plan['totalPrice'] = plan['total_price'] = total
    predictions = plan.setdefault('predictions', {})
    for kind in ('cpu', 'gpu'):
        if kind in parts and kind in predictions:
            predictions[kind]['pred_price'] = safe_int(parts[kind].get('price'), 0)
    _compare_with_budget(plan, predictions, total)

    verified = sum(map(quote_rules.verified_price_info, parts.values()))
    plan['verified_part_count'] = verified
    plan['part_count'] = len(parts)
    plan['total_is_estimate'] = verified < len(parts)
    plan['price_status'] = 'estimated' if plan['total_is_estimate'] else 'verified'
    _price_performance(plan, plan.setdefault('fps', {}), total)


def _compare_with_budget(plan: Dict[str, Any], predictions: Dict[str, Any], total: int) -> None:
    unlimited = plan.get('budget_mode') == 'unlimited'
    tier_budget = 0 if unlimited else safe_int(plan.get('tierBudget'), 0)
    maximum = 0 if unlimited else (safe_int(plan.get('budget_max'), 0) or tier_budget)
    fit = round(budget_fit_score(total, tier_budget), 4)
    predictions['budget_fit'] = fit
    plan.setdefault('debug', {}).update(
        total_price=total, overrun=max(0, total - tier_budget) if tier_budget else 0, budget_fit=fit)
    plan['budget_overrun'] = max(0, total - maximum) if maximum else 0
    if unlimited:
        plan['budget_status'] = 'unlimited'
    elif plan['budget_overrun']:
        plan['budget_status'] = 'over_budget'
    else:
        below = total < safe_int(plan.get('budget_min'), 0)
        plan['budget_status'] = 'under_budget' if below else 'within_budget'


def _price_performance(plan: Dict[str, Any], fps: Dict[str, Any], total: int) -> None:
    averages = fps.get('fps_by_option', {})
    high = safe_float(averages.get('high'), 0.0)
    plan['cost_per_frame'] = fps['cost_per_frame'] = round(total / high) if total > 0 and high > 0 else None
    fps['price_per_frame_by_option'] = {
        option: value_metrics(average, total)['price_per_frame_krw'] for option, average in averages.items()}
    fps['price_per_frame_basis'] = 'total_build_price / average_fps'
    fps['price_per_frame_krw'] = None
    if high <= 0:
        return
    metrics = value_metrics(high, total, fps.get('target_fps'), fps.get('low1_by_option', {}).get('high'),
                            fps.get('target_low1_fps'))
    fps.update({field: metrics[field] for field in (
        'price_per_frame_krw', 'target_fps', 'target_low1_fps', 'target_coverage',
        'low1_target_coverage', 'capacity_label')})
    fps['value_score'] = metrics['score']
    fps['value_label'] = value_label(metrics['score'])
    fps['value_fps_per_1000krw'] = metrics['fps_per_1000krw']
