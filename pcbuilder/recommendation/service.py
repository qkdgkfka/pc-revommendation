"""Answer a request for a recommendation, and remember the answer for a minute."""
from __future__ import annotations

import copy
import json
from threading import RLock
import time
from typing import Any, Dict, List, Mapping, Tuple

from .. import runtime as state
from ..catalogs.part_catalog import CATALOGS
from ..common.cache import fingerprint, SingleFlight
from ..common.files import file_stamp
from ..performance import fps as fps_service
from ..prices import database
from ..prices.database import database_stamp
from ..products import product_import
from ..shops import market_catalog
from ..shops.price_age import freshness_ttl
from .candidates import build_tier_candidates, Estimates
from .inventory import verified_recommendation_inventory
from .parts import is_preferred_gpu, Part
from .request import RecommendationRequest, TIERS
from .tiers import complete_recommendation_tiers, select_ordered_tier_plans

_KEEP_SECONDS = 60
_flight = SingleFlight(max_pending=64)
_cache_lock = RLock()


def _data_revision() -> Tuple[Any, ...]:
    """Identify the data behind a recommendation.

    The products that searches save are left out: the search for the parts of a
    recommendation saves some itself, and an answer is kept for a minute only.
    """
    return (database_stamp(), state.DB_CACHE.get('_generation', 0), file_stamp(market_catalog.SNAPSHOT_PATH),
            file_stamp(product_import.IMPORT_PATH), fps_service.data_revision())


def _cache_key(request: RecommendationRequest) -> Tuple[Any, ...]:
    return json.dumps(request.as_payload(), sort_keys=True, ensure_ascii=False), _data_revision(), fingerprint(CATALOGS)


def recommend(payload: Any) -> Dict[str, Any]:
    request = RecommendationRequest.from_payload(payload)
    database.ensure_db_cache_loaded()
    key = _cache_key(request)
    # Requests at the same time share one answer, so every caller gets a copy of its own.
    return copy.deepcopy(_flight.run(key, lambda: _remembered(request, key)))


def _remembered(request: RecommendationRequest, key: Tuple[Any, ...]) -> Dict[str, Any]:
    with _cache_lock:
        saved = state.RECOMMENDATION_CACHE.get(key)
    if saved:
        saved_at, answer, seconds = saved
        if time.monotonic() - saved_at < seconds:
            return {**answer, 'engine': {**answer['engine'], 'cached': True}}
    answer = _compute(request)
    # A replacement during calculation must never relabel older work as the new revision.
    # Retail refresh writes also skip this insertion; the next stable request can cache.
    if _cache_key(request) == key:
        with _cache_lock:
            state.RECOMMENDATION_CACHE[key] = (
                time.monotonic(), answer, freshness_ttl(answer, maximum=_KEEP_SECONDS))
    return answer


def _compute(request: RecommendationRequest) -> Dict[str, Any]:
    inventory = verified_recommendation_inventory()
    estimates: Estimates = {}
    candidates = {tier: build_tier_candidates(request, tier, shared_fps=estimates, inventory=inventory)
                  for tier in TIERS}
    results = complete_recommendation_tiers(select_ordered_tier_plans(candidates), request)
    # Keep verified retail SKUs and their observed prices intact after selection.
    plans = [plan for plan in results.values() if plan.get('parts')]
    for plan in plans:
        fps_service.attach_graphics_modes(
            plan['fps'], plan['parts']['gpu'], plan['parts']['cpu'], request.game, request.resolution)
    if not plans:
        reason = why_no_build(request, inventory)
        for result in results.values():
            result.update(unavailable_reason='no_build', note=reason)
        warnings = [reason]
    else:
        warnings = _warnings(plans)
    return {
        'input': request.as_payload(),
        'results': results,
        'engine': {
            'mode': 'specification_tiers_v2',
            'db_loaded': state.DB_CACHE.get('loaded', False),
            'catalog': {kind: len(parts) for kind, parts in CATALOGS.items()},
            'db_summary': state.DB_CACHE.get('summary', {}),
            'verified_gpu_prices': len({str(card['id']) for card in inventory['gpu']}),
            'verified_inventory_counts': {kind: len(parts) for kind, parts in inventory.items()},
            'evaluated_cpu_gpu_ram_combinations': len(estimates),
            'cached': False,
        },
        'warning': ' '.join(warnings) or None,
    }


def _warnings(plans: List[Dict[str, Any]]) -> List[str]:
    warnings = []
    if any(plan['total_is_estimate'] for plan in plans):
        warnings.append('현재 판매가를 확인하지 못한 부품은 참고 가격이며, 해당 합계는 예상 금액입니다.')
    if any(plan['budget_status'] == 'over_budget' for plan in plans):
        warnings.append('목표 성능에 맞추기 위해 예산을 최대 20% 초과하는 후보도 검토했습니다. '
                        '카드에서 초과 금액을 확인해 주세요.')
    if len(plans) < len(TIERS):
        warnings.append('일부 등급에서 조건에 맞는 성능 업그레이드 후보가 부족합니다. '
                        '동일한 구성은 반복해서 표시하지 않습니다.')
    return warnings


def why_no_build(request: RecommendationRequest, inventory: Mapping[str, List[Part]]) -> str:
    """Say which wish rules out every build, and what to change about it."""
    if not all(inventory.values()):
        return '실제 판매가와 제품 사진이 확인된 부품으로 호환 구성을 만들 수 없습니다. 잠시 후 다시 조회해주세요.'
    if request.gpu_brands and not any(is_preferred_gpu(card, request.gpu_pref, request.gpu_brands)
                                      for card in inventory['gpu']):
        chip = '' if request.gpu_pref == 'ANY' else f'{request.gpu_pref} '
        return (f'고른 제조사의 {chip}그래픽카드 중에는 판매가가 확인된 제품이 없습니다. '
                'GPU 제조사를 더 선택하거나 모두 해제해 주세요.')
    return '판매가와 제품 사진이 확인된 부품으로 조건에 맞는 구성을 만들 수 없습니다. 예산이나 GPU 선호 조건을 조정해 주세요.'
