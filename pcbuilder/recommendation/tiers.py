"""Choose one build for each tier, so that every step up is noticeably faster."""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Mapping, NamedTuple, Optional, Tuple

from ..common.numbers import safe_float, safe_int
from .parts import model_key
from .request import RecommendationRequest, TIERS

Plan = Dict[str, Any]

# What a build of a higher tier may not have less of, when both are for work.
_WORK_METRICS = ('cpu', 'ram', 'storage', 'work')
_TIER_LABELS = {'low': '실속 구성', 'mid': '균형 구성', 'high': '고성능 구성'}


def plan_ordering_metrics(plan: Plan) -> Dict[str, float]:
    """Return comparable hardware/FPS measurements, never price or tier labels."""
    return {key: safe_float(value) for key, value in plan['debug']['ordering_metrics'].items()}


def tier_upgrade_quality(lower: Plan, upper: Plan) -> int:
    """-1 rejects regressions/marginal steps; 1/2 are CPU/game or GPU/work steps.

    FPS may tie in a capped game. A faster GPU or CPU still provides a real
    tier distinction, whereas an expensive board or PSU alone does not.
    """
    # A better build for less money leaves no reason to offer the lower one.
    if safe_int(upper.get('totalPrice'), 0) < safe_int(lower.get('totalPrice'), 0):
        return -1
    before, after = plan_ordering_metrics(lower), plan_ordering_metrics(upper)
    work = lower.get('mode') == upper.get('mode') == 'work'
    if any(after[key] + 1e-6 < before[key] for key in (_WORK_METRICS if work else before)):
        return -1

    def gained(metric: str, least: float, share: float) -> bool:
        return after[metric] - before[metric] >= max(least, before[metric] * share)

    if work:
        return 2 if gained('work', 5.0, .10) else -1
    # A different SKU or a 5% index change is too small for a distinct tier.
    if model_key(lower['parts']['gpu'], 'gpu') != model_key(upper['parts']['gpu'], 'gpu') and gained('gpu', 3.0, .15):
        return 2
    # CPU-bound games may benefit from the same GPU with a faster CPU, but the
    # selected game must show a material average or 1% Low gain as well.
    bottleneck = (lower.get('fps') or {}).get('bottleneck') or {}
    faster_game = gained('fps', 5.0, .15) or gained('low1', 5.0, .15)
    return 1 if bottleneck.get('limiting_component') == 'cpu' and gained('cpu', 3.0, .10) and faster_game else -1


class _Chain(NamedTuple):
    """Builds of ascending tiers, with the quality of each step between them."""
    plans: Dict[str, Plan]
    steps: Tuple[int, ...]
    score: float

    @property
    def rank(self) -> Tuple[Any, ...]:
        # Prefer meaningful hardware steps before marginal local score gains.
        return (len(self.plans), min(self.steps, default=0), self.score, sum(self.steps),
                -sum(safe_float(plan.get('totalPrice')) for plan in self.plans.values()))


def select_ordered_tier_plans(candidate_sets: Mapping[str, List[Plan]]) -> Dict[str, Plan]:
    """Find the best valid chain with hard component and FPS constraints.

    Dynamic programming retains the best chain ending at each candidate.
    Missing tiers are allowed only when a complete ordered chain is impossible;
    even LOW/HIGH pairs with a missing MID must satisfy the same constraints.
    """
    chains: List[_Chain] = []
    for tier in TIERS:
        shorter = list(chains)
        for plan in candidate_sets.get(tier) or ():
            score = safe_float(plan['debug'].get('candidate_score'))
            best = _Chain({tier: plan}, (), score)
            for chain in shorter:
                step = tier_upgrade_quality(next(reversed(chain.plans.values())), plan)
                if step > 0:
                    longer = _Chain({**chain.plans, tier: plan}, chain.steps + (step,), chain.score + score)
                    best = max(best, longer, key=lambda found: found.rank)
            chains.append(best)
    selected = max(chains, key=lambda chain: chain.rank).plans if chains else {}
    return {tier: selected.get(tier, {}) for tier in TIERS}


def complete_recommendation_tiers(selected: Mapping[str, Plan], request: RecommendationRequest) -> Dict[str, Plan]:
    """Say what each tier adds to the one below, and which tiers no build deserves."""
    completed: Dict[str, Plan] = {}
    previous: Optional[Plan] = None
    for tier in TIERS:
        if not selected.get(tier):
            completed[tier] = {
                'tier': tier, 'unavailable_reason': 'no_distinct_upgrade',
                'note': ('선택한 조건과 판매 후보에서 성능 차이가 있는 추가 구성을 찾지 못했습니다. '
                         '예산이나 GPU 선호 조건을 조정해 주세요.'),
            }
            continue
        plan = completed[tier] = copy.deepcopy(selected[tier])
        if previous:
            plan['tier_upgrade'] = _upgrade(previous, plan, request.mode)
        previous = plan
    return completed


def _upgrade(lower: Plan, upper: Plan, mode: str) -> Dict[str, Any]:
    before, after = plan_ordering_metrics(lower), plan_ordering_metrics(upper)
    gains = {key: round(100 * (after[key] / before[key] - 1), 1)
             for key in ('gpu', 'cpu', 'fps', 'low1', 'work') if before[key] > 0}
    if mode == 'work':
        detail = f'작업 성능 지수 +{gains.get("work", 0):g}%'
    else:
        detail = (f'GPU 성능 지수 +{gains.get("gpu", 0):g}%' if gains.get('gpu', 0) >= 15
                  else f'CPU 병목 개선 · 예상 1% Low +{gains.get("low1", 0):g}%')
        detail += f' · 예상 평균 FPS +{gains.get("fps", 0):g}%'
    return {'from_tier': lower['tier'], 'gains_pct': gains, 'summary': f'{_TIER_LABELS[lower["tier"]]} 대비 {detail}'}
