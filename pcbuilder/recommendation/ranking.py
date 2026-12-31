"""Which single parts a search for builds should try, and in which order."""
from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, List, Mapping, Tuple

from ..catalogs.part_catalog import CATALOGS
from ..catalogs.work_profiles import WORK_PROFILES
from ..common.numbers import clamp, safe_float
from ..hardware.component_compatibility import board_facts, BoardFacts, boards_for
from ..hardware.power_requirements import supply_drawback, SupplyNeed
from ..performance import fps_model
from ..performance.games import game_profile
from ..products.performance_index import gpu_base_perf
from ..products.product_parsing import normalize_text
from .parts import (
    is_desktop_cpu,
    is_desktop_mb,
    is_preferred_gpu,
    is_recommendable_gpu,
    model_key,
    Part,
    part_key,
    PartPrices,
)
from .policy import budget_fit_score, cpu_allowed, cpu_preference, gaming_gpu_target, gpu_preference, performance_fit
from .request import RecommendationRequest
from .work import gpu_work_index, work_component_norms

BUILD_KINDS = ('cpu', 'gpu', 'ram', 'mb', 'psu', 'storage')
# Frame rates are measured with enough memory, and one current game takes 100 to
# 200GB. Less than this is no saving, but a computer that misses its purpose.
GAME_MIN_RAM_GB = 16
# A drive smaller than that of the tier below would rule a faster build out.
GAME_MIN_STORAGE_GB = {'low': 480, 'mid': 960, 'high': 960}

# ---------------------------------------------------------------- what may be used at all


def tier_component_pools(request: RecommendationRequest, tier: str,
                         inventory: Mapping[str, List[Part]] = CATALOGS) -> Dict[str, List[Part]]:
    """Return the parts of each kind that a build of this tier may consist of."""
    pools = {kind: list(inventory.get(kind, ())) for kind in BUILD_KINDS}
    pools['cpu'] = [part for part in pools['cpu'] if is_desktop_cpu(part) and cpu_allowed(part)]
    pools['gpu'] = [part for part in pools['gpu']
                    if is_recommendable_gpu(part) and is_preferred_gpu(part, request.gpu_pref, request.gpu_brands)]
    pools['mb'] = filter_compatible_mb(pools['cpu'], [part for part in pools['mb'] if is_desktop_mb(part)])
    if request.mode == 'game':
        _keep_gaming_sizes(pools, tier)
    pools['ram'] = filter_compatible_ram(pools['mb'], pools['ram'])
    if request.mode == 'work' and request.unlimited:
        _keep_sufficient_for_work(pools, request.work_profile)
    return pools


def filter_compatible_mb(cpu_pool: Iterable[Part], mb_pool: List[Part]) -> List[Part]:
    boards = [(board_facts(board), board) for board in mb_pool]
    usable = {id(board) for cpu in cpu_pool for _, board in boards_for(cpu, None, boards)}
    return [board for board in mb_pool if id(board) in usable]


def filter_compatible_ram(mb_pool: Iterable[Part], ram_pool: Iterable[Part]) -> List[Part]:
    types = {normalize_text(board.get('ram_type')) for board in mb_pool if board.get('ram_type')}
    return [ram for ram in ram_pool if normalize_text(ram.get('type')) in types]


def _preferring(parts: List[Part], condition: Callable[[Part], bool]) -> List[Part]:
    """Keep the parts that meet a condition, or all of them if none does."""
    return [part for part in parts if condition(part)] or parts


def _keep_gaming_sizes(pools: Dict[str, List[Part]], tier: str) -> None:
    def memory(part: Part) -> float:
        return safe_float(part.get('gb'), 16)

    def capacity(part: Part) -> float:
        return safe_float(part.get('capacity'), 1000)

    pools['ram'] = _preferring(pools['ram'], lambda part: memory(part) >= GAME_MIN_RAM_GB)
    pools['storage'] = _preferring(pools['storage'], lambda part: capacity(part) >= GAME_MIN_STORAGE_GB[tier])
    if tier == 'low':
        pools['ram'] = _preferring(pools['ram'], lambda part: memory(part) <= 32)
        pools['storage'] = _preferring(pools['storage'], lambda part: capacity(part) <= 2000)
    elif tier == 'high':
        pools['ram'] = _preferring(pools['ram'], lambda part: memory(part) >= 32)


def _keep_sufficient_for_work(pools: Dict[str, List[Part]], work_profile: str) -> None:
    """Without a limit to the budget there is no reason to offer less than the work needs."""
    needs = WORK_PROFILES[work_profile]['requirements']
    sufficient: Dict[str, Callable[[Part], bool]] = {
        'cpu': lambda part: safe_float(part.get('perf'), 0) >= needs.get('cpu', 0),
        'gpu': lambda part: work_component_norms({'gpu': part})['gpu'] * 100 >= needs.get('gpu', 0),
        'ram': lambda part: safe_float(part.get('gb'), 0) >= needs.get('ram_gb', 16),
        'storage': lambda part: safe_float(part.get('capacity'), 0) >= needs.get('storage_tb', 1) * 1000,
    }
    for kind, condition in sufficient.items():
        pools[kind] = [part for part in pools[kind] if condition(part)]

# ---------------------------------------------------------------- processors and graphics cards


_GPU_SHARE_OF_BUDGET = {'1080': 0.40, '1440': 0.49, '2160': 0.58}
_CPU_SHARE_OF_BUDGET = {'1080': 0.18, '1440': 0.13, '2160': 0.10}
_CPU_TARGETS = {'low': 58, 'mid': 68, 'high': 76}


def score_gpu(part: Part, price: int, request: RecommendationRequest, tier: str) -> float:
    """Rate a graphics card for games by its speed and, within a budget, by its price."""
    resolution, refresh, budget = request.resolution, request.refresh, request.tier_budget(tier)
    price = max(1, price)
    performance = gpu_base_perf(part, resolution)
    fit = performance_fit(performance, gaming_gpu_target(resolution, refresh, tier))
    if not budget:
        return fit + 0.05 * gpu_preference(part)
    target_price = budget * _GPU_SHARE_OF_BUDGET[resolution]
    price_fit = 1.0 - min(1.0, abs(price - target_price) / max(1.0, target_price))
    resolution_bonus = (0.16 if resolution == '2160' and performance >= 50
                        else 0.08 if resolution == '1440' else 0.04)
    refresh_bonus = 0.08 if refresh >= 144 and resolution == '1080' else 0.03 if refresh >= 120 else 0.0
    tier_match = 0.08 if part.get('tier') == tier else 0.0
    measured_bonus = 0.08 if fps_model.db_lookup_benchmarks(part, request.game) else 0.0
    value_bonus = clamp((performance / max(1.0, price / 100000.0)) / 4.0, 0.0, 0.18)
    genre, _ = game_profile(request.game)
    if genre == 'fps' and resolution == '1080':
        value_bonus += 0.03
    if genre == 'sim':
        value_bonus -= 0.02
    return (0.23 * price_fit + 0.53 * fit + resolution_bonus + refresh_bonus + tier_match + measured_bonus
            + value_bonus + gpu_preference(part))


def score_cpu(part: Part, price: int, request: RecommendationRequest, tier: str) -> float:
    """Rate a processor for games by its speed and, within a budget, by its price."""
    resolution, budget = request.resolution, request.tier_budget(tier)
    target = _CPU_TARGETS[tier]
    if resolution == '1080' and request.refresh >= 144 and game_profile(request.game)[0] in {'fps', 'mmo', 'sim'}:
        target += 8
    fit = performance_fit(safe_float(part.get('perf')), target)
    if not budget:
        return fit + 0.05 * cpu_preference(part, 'game')
    target_price = budget * _CPU_SHARE_OF_BUDGET[resolution]
    # No bonus for spending up to an allocation once a sufficient CPU is found.
    price_fit = 1.0 - min(1.0, max(0.0, max(1, price) - target_price) / max(1.0, target_price))
    return 0.48 * price_fit + 0.52 * fit + 0.05 * cpu_preference(part, 'game')


def score_for_work(part: Part, kind: str, price: int, request: RecommendationRequest, tier: str) -> float:
    """Rate a processor or a graphics card by what the work of the request needs."""
    profile, budget = WORK_PROFILES[request.work_profile], request.tier_budget(tier)
    target = min(100.0, profile['requirements'].get(kind, 50) * {'low': 1.0, 'mid': 1.25, 'high': 1.6}[tier])
    performance = gpu_work_index(part) if kind == 'gpu' else safe_float(part.get('perf'))
    fit = performance_fit(min(100, performance), target)
    if budget:
        fit += 0.2 * budget_fit_score(price, budget * profile['weights'].get(kind, 0.2))
    return fit


def rank_models(parts: List[Part], kind: str, request: RecommendationRequest, tier: str,
                prices: PartPrices, limit: int) -> List[Part]:
    """Return the most suitable processors or graphics cards, of each model the cheapest one."""
    def rate(part: Part) -> float:
        price = prices(part, kind)
        if request.mode == 'work':
            return score_for_work(part, kind, price, request, tier)
        return (score_gpu if kind == 'gpu' else score_cpu)(part, price, request, tier)

    # The cheapest verified SKU represents each performance model. A more
    # expensive cooler/retailer must not hide a feasible complete build.
    models: Dict[str, Tuple[float, Part]] = {}
    for score, part in sorted(((rate(part), part) for part in parts),
                              key=lambda item: (prices(item[1], kind), -item[0], part_key(item[1]))):
        models.setdefault(model_key(part, kind), (score, part))
    ranked = [part for _, part in sorted(
        models.values(), key=lambda item: (-item[0], prices(item[1], kind), part_key(item[1])))]
    if limit < 3 or not ranked:
        return ranked[:limit]

    def performance(part: Part) -> float:
        return gpu_base_perf(part, request.resolution) if kind == 'gpu' else safe_float(part.get('perf'))

    # Keep affordable and fast endpoints in the search: price-fit ranking alone
    # can discard every CPU/GPU needed to form a monotone three-tier sequence.
    cheapest = min(ranked, key=lambda part: (prices(part, kind), part_key(part)))
    fastest = max(ranked, key=lambda part: (performance(part), -prices(part, kind)))
    endpoints = [cheapest] if cheapest is fastest else [cheapest, fastest]
    return (endpoints + [part for part in ranked if all(part is not end for end in endpoints)])[:limit]

# ---------------------------------------------------------------- everything else


def best_value(rated: Iterable[Tuple[int, Part]], kind: str, prices: PartPrices) -> List[Part]:
    """Sort parts by their price and what speaks against each of them, both in won."""
    return [part for _, part in sorted(
        rated, key=lambda item: (prices(item[1], kind) + item[0], part_key(item[1])))]


def mb_candidates_for(cpu: Part, ram: Part, boards: List[Tuple[BoardFacts, Part]], prices: PartPrices) -> List[Part]:
    """Return the boards that fit a processor and memory, the best value first."""
    return best_value(boards_for(cpu, ram, boards), 'mb', prices)


def psu_candidates_for(need: SupplyNeed, psu_pool: Iterable[Part], prices: PartPrices) -> List[Part]:
    """Return the power supplies with enough output and the right cables, the best value first."""
    rated = ((supply_drawback(psu, need), psu) for psu in psu_pool)
    return best_value([(cost, psu) for cost, psu in rated if cost is not None], 'psu', prices)


def undominated_parts(parts: Iterable[Part], kind: str, merits: Callable[[Part], Tuple[Any, ...]],
                      prices: PartPrices) -> List[Part]:
    """Leave out every part that another one matches in all its merits for the same money or less.

    The first merit names what cannot be compared, such as the type of memory;
    of the others more is better. The remaining parts contain the best choice
    for any budget, so a search does not have to look at all products of a shop.
    """
    kept: Dict[Any, List[Tuple[List[float], Part]]] = {}
    for part in sorted(parts, key=lambda part: (prices(part, kind), part_key(part))):
        group, *values = merits(part)
        rivals = kept.setdefault(group, [])
        if not any(all(mine <= other for mine, other in zip(values, rival)) for rival, _ in rivals):
            rivals.append((values, part))
    return [part for rivals in kept.values() for _, part in rivals]
