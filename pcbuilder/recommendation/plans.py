"""Describe a chosen build to the visitor: its parts, what it costs, what it delivers, and why it was chosen."""
from __future__ import annotations

from typing import Any, Dict, List, Mapping

from .. import runtime as state
from ..common.numbers import clamp, safe_float, safe_int
from ..hardware.component_compatibility import platform_compatibility
from ..hardware.power_requirements import power_summary, recommended_psu_watt
from ..performance.games import game_profile
from ..performance.value import value_label, value_metrics
from ..prices import pricing
from ..products.graphics_names import gpu_maker_label
from ..products.performance_index import gpu_base_perf
from ..shops.quote_rules import verified_price_info
from .parts import Part
from .policy import budget_fit_score, BUDGET_HEADROOM, gaming_power_weights
from .request import RecommendationRequest
from .work import estimate_work_scores

_BUDGET_SHARES = {
    '1080': {'gpu': 0.40, 'cpu': 0.23, 'ram': 0.10, 'mb': 0.08, 'psu': 0.08, 'storage': 0.11},
    '1440': {'gpu': 0.49, 'cpu': 0.17, 'ram': 0.09, 'mb': 0.08, 'psu': 0.08, 'storage': 0.09},
    '2160': {'gpu': 0.58, 'cpu': 0.13, 'ram': 0.08, 'mb': 0.07, 'psu': 0.08, 'storage': 0.06},
}
_FAST_DISPLAY_CHANGES = {'cpu': 0.04, 'gpu': -0.02, 'ram': 0.01}
_GENRE_CHANGES = {
    'sim': {'cpu': 0.03, 'gpu': -0.02},
    'mmo': {'cpu': 0.02, 'ram': 0.01},
    'rpg': {'gpu': 0.01},
}
_TIER_CHANGES = {'low': {'gpu': -0.02, 'storage': 0.02}, 'high': {'gpu': 0.03, 'storage': -0.01}}
_RESOLUTION_NAMES = {'1080': 'FHD', '1440': 'QHD', '2160': '4K'}
_GENRE_REASONS = {
    'fps': 'FPS 장르라 CPU 응답성과 1% Low 안정성을 더 반영',
    'rpg': 'AAA/RPG 장르라 GPU 평균 FPS와 VRAM 여유를 더 반영',
    'sim': '시뮬레이션 장르라 CPU와 RAM 비중을 강화',
}


def budget_allocations(request: RecommendationRequest, tier: str) -> Dict[str, int]:
    """Return how the budget of a tier is usually spent on the parts."""
    shares = dict(_BUDGET_SHARES[request.resolution])
    fast_display = request.refresh >= 144 and request.resolution == '1080'
    genre, _ = game_profile(request.game)
    for changes in (_FAST_DISPLAY_CHANGES if fast_display else {}, _GENRE_CHANGES.get(genre, {}), _TIER_CHANGES.get(tier, {})):
        for kind, change in changes.items():
            shares[kind] += change
    budget, total = request.tier_budget(tier), sum(shares.values())
    allocation = {f'{kind}Budget': int(budget * (share / total)) for kind, share in shares.items()}
    allocation['gpuBudget'] += budget - sum(allocation.values())
    return allocation


def build_power_score(parts: Mapping[str, Part], resolution: str) -> float:
    """Return one number for the hardware of a gaming build, whatever the game."""
    gpu, cpu, ram, storage = (parts.get(kind) or {} for kind in ('gpu', 'cpu', 'ram', 'storage'))
    gpu_score = clamp(gpu_base_perf(gpu, resolution) / 100.0, 0.0, 1.12) * 100.0
    cpu_score = clamp(safe_float(cpu.get('perf')) / 100.0, 0.0, 1.08) * 100.0
    ram_score = clamp(safe_float(ram.get('gb'), 16.0) / 64.0) * 100.0
    storage_score = clamp(safe_float(storage.get('capacity'), 1000.0) / 2000.0) * 100.0
    gpu_weight, cpu_weight = gaming_power_weights(resolution)
    return round(gpu_weight * gpu_score + cpu_weight * cpu_score + 0.08 * ram_score + 0.04 * storage_score, 3)


def _reasons(request: RecommendationRequest, fps: Dict[str, Any]) -> List[str]:
    reasons = [f'{_RESOLUTION_NAMES[request.resolution]} 기준으로 조합 전체 가격과 호환성 계산',
               f'{request.refresh}Hz 목표에 맞춘 GPU/CPU/RAM 병목 보정']
    genre, _ = game_profile(request.game)
    if fps['low1_by_option']['high'] is None:
        reasons.append('1% Low 실측 자료가 없어 평균 FPS와 부품 성능을 기준으로 추천')
    elif genre in _GENRE_REASONS:
        reasons.append(_GENRE_REASONS[genre])
    if request.gpu_pref != 'ANY':
        reasons.append(f'{request.gpu_pref} 선호를 우선 반영')
    if request.gpu_brands:
        reasons.append('GPU 제조사 가격 후보 우선: ' + ', '.join(map(gpu_maker_label, request.gpu_brands)))
    if fps['fps_source'] in {'measured_benchmark', 'benchmark_calibrated'}:
        reasons.append('공개 게임별 실측 벤치마크를 기준 구성·해상도·프리셋별로 반영')
    reasons.append('RAM·SSD는 같은 용량의 제품끼리 제조사 인지도·명시된 사양·추가 비용을 함께 비교')
    if state.DB_CACHE.get('loaded'):
        reasons.append('SQLite 벤치마크/가격 데이터 우선 사용')
    return reasons


def _predictions(tier: str, parts: Mapping[str, Part], resolution: str, overall: float) -> Dict[str, Any]:
    def prediction(kind: str, index: float) -> Dict[str, Any]:
        part = parts[kind]
        return {'id': part.get('id'), 'label': part.get('name'), 'confidence': round(clamp(index), 4)}

    return {
        'tier': {'label': tier, 'confidence': overall},
        'cpu': prediction('cpu', safe_float(parts['cpu'].get('perf')) / 100.0),
        'gpu': prediction('gpu', gpu_base_perf(parts['gpu'], resolution) / 100.0),
        'ram': prediction('ram', safe_float(parts['ram'].get('gb')) / 64.0),
        'overall_score': overall,
    }


def make_plan(request: RecommendationRequest, tier: str, parts: Mapping[str, Part], score: float,
              fps: Dict[str, Any]) -> Dict[str, Any]:
    """Return a build in the form that the page shows."""
    cpu, gpu, ram, mb, psu, storage = (parts[kind] for kind in ('cpu', 'gpu', 'ram', 'mb', 'psu', 'storage'))
    averages, high_low1 = fps['fps_by_option'], fps['low1_by_option']['high']
    high_average = safe_float(averages['high'])
    power_score = build_power_score(parts, request.resolution)
    work_scores = estimate_work_scores(parts, request.work_profile)
    selected_work = work_scores[request.work_profile]
    plan = {
        'tier': tier,
        'mode': request.mode,
        'budget_mode': request.budget_mode,
        'tierBudget': request.tier_budget(tier),
        'budget_min': request.budget_min,
        'budget_max': request.budget_max,
        'budget_headroom_pct': 0 if request.unlimited else int(BUDGET_HEADROOM * 100),
        'allocation': budget_allocations(request, tier),
        'parts': {kind: pricing.summarize_part(part, kind) for kind, part in parts.items()},
        'predictions': _predictions(tier, parts, request.resolution, round(clamp(score / 2.0), 4)),
        'fps': dict(fps),
        'compatibility': platform_compatibility(cpu, mb, ram, gpu),
        'power': power_summary(cpu, gpu, psu),
        'estimatedFPS': {preset: averages.get(preset) for preset in ('low', 'medium', 'high', 'ultra')},
        'work_scores': work_scores,
        'selected_work': {'id': request.work_profile,
                          **{field: selected_work[field] for field in ('name', 'label', 'level', 'score')}},
        'note': ('검증된 게임별 실측 FPS에 CPU·GPU 처리 한계를 반영합니다. '
                 '실측이 없는 옵션과 구성은 보정 추정으로 표시합니다.'),
        'why': _reasons(request, fps),
        'debug': {
            'high_avg': high_average,
            'high_low1': high_low1,
            'power_score': power_score,
            'candidate_score': round(score, 4),
            'recommended_psu_watt': recommended_psu_watt(cpu, gpu),
            'ordering_metrics': {
                'gpu': gpu_base_perf(gpu, request.resolution),
                **{f'gpu_{resolution}': gpu_base_perf(gpu, resolution) for resolution in ('1080', '1440', '2160')},
                'cpu': safe_float(cpu.get('perf')),
                'ram': safe_float(ram.get('gb')),
                'storage': safe_float(storage.get('capacity')),
                'power': power_score,
                'fps': high_average,
                'low1': high_low1,
                'work': selected_work['score'] if request.mode == 'work' else 0.0,
            },
        },
    }
    recompute_plan_total(plan)
    return plan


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

    verified = sum(map(verified_price_info, parts.values()))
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
