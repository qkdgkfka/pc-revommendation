"""Search the parts that are on sale for the best builds of one tier."""
from __future__ import annotations

from itertools import islice, zip_longest
from typing import Any, Dict, Iterator, List, Mapping, NamedTuple, Optional, Tuple

from ..catalogs.part_catalog import CATALOGS
from ..common.numbers import safe_float
from ..hardware.component_compatibility import board_facts
from ..hardware.power_requirements import card_demand, cpu_peak_watt, supply_need, SupplyNeed
from ..performance import fps as fps_service
from ..performance.games import low1_ratio_for_genres, target_fps_for_game
from ..products.performance_index import gpu_base_perf
from .component_quality import quality_value_scores
from .parts import memory_key, memory_platforms, model_key, Part, part_key, PartPrices
from .plans import make_plan
from .policy import (
    AMD_GAMING_PREFERENCE,
    budget_fit_score,
    build_preference,
    CORE_ULTRA_PREFERENCE,
    cpu_preference,
    gaming_gpu_target,
    gaming_objective,
    performance_fit,
    storage_preference,
    target_price_fit,
)
from .ranking import mb_candidates_for, psu_candidates_for, rank_models, tier_component_pools, undominated_parts
from .request import RecommendationRequest
from .work import score_work_profile

Pools = Mapping[str, List[Part]]
Estimates = Dict[Tuple[str, str, Any], Dict[str, Any]]

_MODELS_FOR_WORK = 10
_WORK_TARGETS = {'low': 65, 'mid': 82, 'high': 100}


class Build(NamedTuple):
    score: float
    parts: Dict[str, Part]
    total: int

    @property
    def rank(self) -> Tuple[Any, ...]:
        """Sort the best build first, of equal ones the cheapest, and always in the same order."""
        return -self.score, self.total, tuple(
            part_key(self.parts[kind]) for kind in ('gpu', 'cpu', 'ram', 'storage', 'mb', 'psu'))


class Accessory(NamedTuple):
    """Memory or a drive, with the points and the price that it adds to a build."""
    part: Part
    value: float
    price: int


class CandidateEvaluationCache:
    """Find out once what the builds of a tier have in common: frame rates, boards and power supplies."""

    def __init__(self, request: RecommendationRequest, prices: PartPrices, mb_pool: List[Part],
                 psu_pool: List[Part], shared_fps: Optional[Estimates] = None) -> None:
        self.request = request
        self.prices = prices
        self.boards = [(board_facts(board), board) for board in mb_pool]
        self.psu_pool = psu_pool
        self.shared_fps = shared_fps if shared_fps is not None else {}
        self.motherboards: Dict[Tuple[str, str], Optional[Part]] = {}
        self.cpu_watts: Dict[str, int] = {}
        self.card_demands: Dict[str, Any] = {}
        self.power_supplies: Dict[SupplyNeed, Optional[Part]] = {}

    def fps_for(self, gpu: Part, cpu: Part, ram: Part, *, complete: bool = True) -> Dict[str, Any]:
        """Estimate every graphics preset, or only the high one that ranks candidates."""
        # Modules with the same specifications share one estimate, and all tiers use the same ones.
        key = part_key(gpu), part_key(cpu), memory_key(ram)
        known = self.shared_fps.get(key)
        if known is None or complete and 'low' not in known['fps_by_option']:
            request = self.request
            known = self.shared_fps[key] = fps_service.estimate_fps_bundle(
                gpu, cpu, ram, request.game, request.resolution, request.refresh, list(request.genres),
                high_only=not complete)
        return known

    def motherboard_for(self, cpu: Part, ram: Part) -> Optional[Part]:
        key = part_key(cpu), part_key(ram)
        if key not in self.motherboards:
            self.motherboards[key] = next(iter(mb_candidates_for(cpu, ram, self.boards, self.prices)), None)
        return self.motherboards[key]

    def power_supply_for(self, cpu: Part, gpu: Part) -> Optional[Part]:
        cpu_key, gpu_key = part_key(cpu), part_key(gpu)
        if cpu_key not in self.cpu_watts:
            self.cpu_watts[cpu_key] = cpu_peak_watt(cpu)
        if gpu_key not in self.card_demands:
            self.card_demands[gpu_key] = card_demand(gpu)
        need = supply_need(self.cpu_watts[cpu_key], self.card_demands[gpu_key])
        if need not in self.power_supplies:
            self.power_supplies[need] = next(iter(psu_candidates_for(need, self.psu_pool, self.prices)), None)
        return self.power_supplies[need]


class TierSearch:
    """Combine all parts of a tier, and keep the best build with each pair of graphics card and processor."""

    def __init__(self, request: RecommendationRequest, tier: str, pools: Pools, prices: PartPrices,
                 shared_fps: Optional[Estimates] = None) -> None:
        self.request, self.tier, self.pools, self.prices = request, tier, pools, prices
        self.tier_budget = request.tier_budget(tier)
        self.ceiling = request.search_ceiling
        self.evaluations = CandidateEvaluationCache(request, prices, pools['mb'], pools['psu'], shared_fps)
        self.gpu_target = gaming_gpu_target(request.resolution, request.refresh, tier)
        self.target_fps = target_fps_for_game(request.refresh, request.game)
        self.target_low1 = self.target_fps * low1_ratio_for_genres(request.genres)

    def best_builds(self) -> List[Build]:
        """Return the best build with each pair of card and processor, the best one first."""
        cards, processors = self._ranked('gpu'), self._processors()
        memory, drives = self._memory(), self._drives()
        best: Dict[Tuple[str, str], Build] = {}
        for gpu in cards:
            for cpu in processors:
                pair = model_key(gpu, 'gpu'), model_key(cpu, 'cpu')
                for build in self._builds_with(gpu, cpu, memory, drives):
                    if pair not in best or build.rank < best[pair].rank:
                        best[pair] = build
        return sorted(best.values(), key=lambda build: build.rank)

    # ------------------------------------------------------------ the parts to combine

    def _ranked(self, kind: str) -> List[Part]:
        # Every processor and card counts for a game: which one reaches the target
        # depends on both, so no ranking of one kind alone may leave a model out.
        limit = len(self.pools[kind]) if self.request.mode == 'game' else _MODELS_FOR_WORK
        return rank_models(self.pools[kind], kind, self.request, self.tier, self.prices, limit)

    def _processors(self) -> List[Part]:
        """Return the ranked processors, and the cheapest of each family that is preferred."""
        processors = self._ranked('cpu')
        for preference in (AMD_GAMING_PREFERENCE, CORE_ULTRA_PREFERENCE):
            family = [part for part in self.pools['cpu'] if cpu_preference(part, self.request.mode) == preference]
            if family:
                cheapest = min(family, key=lambda part: self.prices(part, 'cpu'))
                if cheapest not in processors:
                    processors.append(cheapest)
        return processors

    def _quality(self, kind: str) -> Dict[str, float]:
        pool = self.pools[kind]
        return dict(zip(map(part_key, pool), quality_value_scores(pool, kind, lambda part: self.prices(part, kind))))

    def _memory(self) -> List[Accessory]:
        quality = self._quality('ram')

        def merits(ram: Part) -> Tuple[Any, ...]:
            generation, capacity, speed = memory_key(ram)
            return (generation, capacity, *memory_platforms(ram)), speed, quality[part_key(ram)]

        return [Accessory(ram, 0.45 * quality[part_key(ram)], self.prices(ram, 'ram'))
                for ram in undominated_parts(self.pools['ram'], 'ram', merits, self.prices)]

    def _drives(self) -> List[Accessory]:
        quality = self._quality('storage')
        sufficient = 2000 if self.tier == 'high' else 1000

        def value(drive: Part) -> float:
            capacity = (0.5 * min(1.0, safe_float(drive.get('capacity')) / sufficient)
                        if self.request.mode == 'game' else 0.0)
            return 0.45 * quality[part_key(drive)] + 0.3 * storage_preference(drive) + capacity

        def merits(drive: Part) -> Tuple[Any, ...]:
            return None, safe_float(drive.get('capacity')), value(drive)

        return [Accessory(drive, value(drive), self.prices(drive, 'storage'))
                for drive in undominated_parts(self.pools['storage'], 'storage', merits, self.prices)]

    # ------------------------------------------------------------ combining and rating them

    def _builds_with(self, gpu: Part, cpu: Part, memory: List[Accessory], drives: List[Accessory]) -> Iterator[Build]:
        """Yield builds with this card and processor within the budget, each at least as good as those before it."""
        # Board and power supply do not change the frame rate, so the best
        # value among the fitting ones never makes a build worse.
        psu = self.evaluations.power_supply_for(cpu, gpu)
        if psu is None:
            return
        gaming, highest = self.request.mode == 'game', float('-inf')
        price_of_pair = self.prices(gpu, 'gpu') + self.prices(cpu, 'cpu') + self.prices(psu, 'psu')
        cheapest_drive = min(drive.price for drive in drives)
        for ram in memory:
            mb = self.evaluations.motherboard_for(cpu, ram.part)
            if mb is None:
                continue
            price = price_of_pair + ram.price + self.prices(mb, 'mb')
            if price + cheapest_drive > self.ceiling:
                continue
            rating = self._gaming_rating(gpu, cpu, ram.part) if gaming else 0.0
            for drive in drives:
                total = price + drive.price
                if not 0 < total <= self.ceiling:
                    continue
                parts = {'cpu': cpu, 'gpu': gpu, 'ram': ram.part, 'mb': mb, 'psu': psu, 'storage': drive.part}
                score = (rating + target_price_fit(total, self.tier_budget, self.request.budget_max or 0, self.tier)
                         if gaming else self._work_rating(parts, total)) + ram.value + drive.value
                if score >= highest:
                    highest = score
                    yield Build(score, parts, total)

    def _gaming_rating(self, gpu: Part, cpu: Part, ram: Part) -> float:
        """Rate everything about a gaming build but its price and its accessories."""
        outlook = self.evaluations.fps_for(gpu, cpu, ram, complete=False)['high_setting_outlook']
        low1 = outlook['low1_fps']
        return gaming_objective(
            parts={'cpu': cpu, 'gpu': gpu}, cpu_price=self.prices(cpu, 'cpu'), gpu_price=self.prices(gpu, 'gpu'),
            ram_gb=safe_float(ram.get('gb'), 16), gpu_perf=gpu_base_perf(gpu, self.request.resolution),
            gpu_target=self.gpu_target, cpu_loss=outlook['cpu_loss'],
            fps_ratio=outlook['avg_fps'] / max(1.0, self.target_fps), uncertainty=outlook['uncertainty'],
            low1_ratio=None if low1 is None else low1 / max(1.0, self.target_low1),
            low1_uncertainty=outlook['low1_uncertainty'], resolution=self.request.resolution)

    def _work_rating(self, parts: Mapping[str, Part], total: int) -> float:
        score = score_work_profile(parts, self.request.work_profile)
        rating = 6.0 * performance_fit(score, _WORK_TARGETS[self.tier]) + 0.3 * build_preference(parts, 'work')
        return rating if self.request.unlimited else rating + 1.4 * budget_fit_score(total, self.tier_budget)


def _in_turns(builds: List[Build]) -> Iterator[Build]:
    """Yield the best build with each graphics card before the second best one with any of them.

    Each card retains alternative CPUs so global ordering can avoid a locally
    optimal CPU that would block a faster GPU in the next tier.
    """
    by_card: Dict[str, List[Build]] = {}
    for build in builds:
        by_card.setdefault(model_key(build.parts['gpu'], 'gpu'), []).append(build)
    return (build for turn in zip_longest(*by_card.values()) for build in turn if build is not None)


def build_tier_candidates(payload: Any, tier: str, limit: int = 36, shared_fps: Optional[Estimates] = None,
                          inventory: Pools = CATALOGS) -> List[Dict[str, Any]]:
    """Return the plans from which the builds of a tier are chosen, the best ones with each graphics card first."""
    request, prices = RecommendationRequest.from_payload(payload), PartPrices()
    pools = tier_component_pools(request, tier, inventory)
    if not all(pools.values()):
        return []
    # Even an unrealistically cheap mix cannot fit: skip combinatorial search.
    if sum(min(prices(part, kind) for part in pool) for kind, pool in pools.items()) > request.search_ceiling:
        return []
    with fps_service.estimate_batch():
        search = TierSearch(request, tier, pools, prices, shared_fps)
        return [make_plan(request, tier, build.parts, build.score, search.evaluations.fps_for(
                    build.parts['gpu'], build.parts['cpu'], build.parts['ram']))
                for build in islice(_in_turns(search.best_builds()), limit)]
