"""Explicit recommendation preferences. These never alter measured FPS.

The first half turns a predicted frame rate and a price into points. The second
half reads from the name of a part what the site prefers for other reasons than
its speed. Reasons and numbers: docs/recommendation-policy.md.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, Mapping, Optional, Tuple

from .component_quality import recognized_brand

Part = Dict[str, Any]

# A selected amount is a target; unlimited mode has no synthetic budget.
BUDGET_HEADROOM = 0.20

# What a tier pays for performance that the target does not need, in points of the
# objective per whole budget: within the tier's own share of it, and beyond that
# share up to the amount that the visitor selected.
_TIER_PRICE_WEIGHTS = {'low': (3.0, 9.0), 'mid': (1.0, 6.0), 'high': (0.3, 0.3)}

# Points of the objective for a build that is certain to reach the target. They
# outweigh every other preference; the average counts more than the 1% low.
_AVERAGE_TARGET_WEIGHT, _LOW_TARGET_WEIGHT = 7.0, 4.0
# How much of the money for processor and graphics card the processor may take.
_CPU_ALLOWANCE = {'1080': 0.35, '1440': 0.28, '2160': 0.22}

# Catalog performance indices, not FPS promises.
_GPU_TARGETS = {
    '1080': {'low': 46.0, 'mid': 62.0, 'high': 80.0},
    '1440': {'low': 38.0, 'mid': 55.0, 'high': 74.0},
    '2160': {'low': 32.0, 'mid': 48.0, 'high': 65.0},
}
# 4K high-refresh anchors: RTX 5070 Ti / RTX 5080 / RTX 5090 or comparable available hardware.
_FAST_4K_GPU_TARGETS = {'low': 52.0, 'mid': 65.0, 'high': 90.0}


def budget_fit_score(total: float, target: float) -> float:
    if not target:
        return 1.0
    # Never reward spending more just to reach a minimum amount.
    return max(-1.0, 1.0 - max(0, total - target) / (target * 0.35))


def target_price_fit(total: int, tier_budget: int, maximum: int, tier: str) -> float:
    """Rate a price downwards from 0, in points of the gaming objective.

    A tier's share of the budget only says where to look first: reaching the
    target frame rate is worth going beyond it. Exceeding the selected amount
    costs little for the first percents and more with each one after them, so
    that a build does so only to come closer to the target.
    """
    if not maximum:
        return 0.0
    within, beyond = _TIER_PRICE_WEIGHTS[tier]
    share = min(tier_budget, maximum)
    spent = min(total, maximum)
    overrun = max(0.0, total / maximum - 1.0)
    return -(within * min(spent, share) + beyond * max(0, spent - share)) / maximum - 4.0 * overrun - 40.0 * overrun ** 2


def _normal_share_below(value: float) -> float:
    return 0.5 * (1.0 + math.erf(value / math.sqrt(2.0)))


def target_fit(ratio: float, uncertainty: float = 0.0) -> float:
    """Rate a predicted frame rate, given relative to its target, from 0 to 1.

    Half of it is how much of the target the build is expected to deliver, half
    how likely it is to deliver all of it. The prediction may be off by a
    `uncertainty` (the standard deviation of its logarithm): a build predicted
    to hit the target exactly misses it half of the time, so a margin counts
    until it covers the likely error, and nothing beyond that does.
    """
    if ratio <= 0:
        return 0.0
    if uncertainty <= 0:
        return 0.5 * min(1.0, ratio) + (0.5 if ratio >= 1.0 else 0.0)
    margin = math.log(ratio) / uncertainty
    reached = _normal_share_below(margin)
    delivered = reached + ratio * math.exp(uncertainty ** 2 / 2) * _normal_share_below(-margin - uncertainty)
    return 0.5 * min(1.0, delivered) + 0.5 * reached


def performance_fit(value: float, target: float) -> float:
    """Prefer meeting a tier's specification, with diminishing excess capacity."""
    ratio = max(0.0, value) / max(1.0, target)
    return min(1.0, ratio) - min(0.8, max(0.0, ratio - 1.0) * 0.6)


def gaming_gpu_target(resolution: str, refresh: int, tier: str) -> float:
    """Return the performance index that a graphics card of this tier should have."""
    if resolution == '2160' and refresh >= 120:
        return _FAST_4K_GPU_TARGETS[tier]
    return _GPU_TARGETS[resolution][tier] * (1.18 if refresh >= 144 else 1.08 if refresh >= 120 else 1.0)


def gaming_power_weights(resolution: str) -> Tuple[float, float]:
    """Return how much graphics card and processor count at a resolution."""
    return {'1080': (0.64, 0.24), '1440': (0.70, 0.18), '2160': (0.76, 0.12)}[resolution]


def gaming_objective(*, parts: Mapping[str, Part], cpu_price: float, gpu_price: float, ram_gb: float,
                     gpu_perf: float, gpu_target: float, cpu_loss: float,
                     fps_ratio: float, low1_ratio: Optional[float],
                     uncertainty: float = 0.0, low1_uncertainty: float = 0.0, resolution: str = '1080') -> float:
    """Rate a gaming build by everything but its price and its accessories.

    Selected-game average/1% Low attainment drives the recommendation.
    Catalog targets are a secondary preference, including for capped games;
    these utility weights never change the FPS prediction or source data.
    """
    average_fit = target_fit(fps_ratio, uncertainty)
    # Missing low evidence transfers this objective's weight to average
    # attainment. It is neither zero performance nor an invented low FPS.
    low_fit = average_fit if low1_ratio is None else target_fit(low1_ratio, low1_uncertainty)
    shortfall = 1.0 - min(1.0, max(0.0, fps_ratio), max(0.0, fps_ratio if low1_ratio is None else low1_ratio))
    cpu_share = cpu_price / max(1.0, cpu_price + gpu_price)
    # A soft preference, not a CPU cutoff: meaningful measured FPS/1% Low
    # gains can still justify a faster CPU in CPU-limited games.
    cpu_spending_penalty = min(1.2, max(0.0, cpu_share - _CPU_ALLOWANCE[resolution]) * 3.0) if gpu_price else 0.0
    score = (_AVERAGE_TARGET_WEIGHT * average_fit
             + _LOW_TARGET_WEIGHT * low_fit
             + 1.6 * min(1.25, max(0.0, gpu_perf) / max(1.0, gpu_target))
             + 0.3 * min(1.0, ram_gb / 32.0)
             - shortfall * min(0.6, max(0.0, cpu_loss - 0.10) * 1.5)
             - cpu_spending_penalty)
    return score + 0.3 * build_preference(parts, 'game')

# ---------------------------------------------------------------- what a name tells


# Retail names take precedence over stale/inconsistent derived metadata.
# Avoid matching Korean core counts such as "(8코어/16스레드)" on AMD listings.
_INTEL = re.compile(r'\bintel\b|인텔|\bcore\b|코어\s*(?:i[3579]|ultra|울트라|프로세서|x|2)')
_AMD = re.compile(r'\bamd\b|\bryzen\b|라이젠')
_CORE_ULTRA_200 = re.compile(r'(?:ultra|울트라).*?(?<![0-9])2[0-9]{2}(?:k|kf|f|t)?(?![a-z0-9])')
_CORE_MODEL = re.compile(r'(?<![a-z0-9])([0-9]{4,5})(?:kf|k|f|t|s)?(?![a-z0-9])')
_CORE_GENERATIONS = {'10', '11', '12', '13', '14'}
_CORE_ULTRA_GENERATION = 15  # Internal ordering only; public name is Core Ultra 200S.

# Auditable product-family preference, not a claim about measured quality.
_GPU_BANDS = (
    ('premium', re.compile(r'\b(?:suprim|strix|aorus|nitro|trio)\b|hall of fame')),
    ('entry', re.compile(r'\b(?:phoenix|aero itx|shadow)\b')),
    ('preferred', re.compile(r'\b(?:ventus|dual|prime|eagle|pulse|swift|qick|twin edge|windforce)\b|gaming oc')),
)
_GPU_BAND_PREFERENCE = {'preferred': 0.06, 'unknown': 0.02, 'entry': 0.0, 'premium': 0.005}

AMD_GAMING_PREFERENCE, CORE_ULTRA_PREFERENCE = 0.10, 0.05
_M2 = re.compile(r'm[. ]?2')


def _names(part: Part) -> str:
    return ' '.join(str(part.get(key) or '') for key in ('product_name', 'name')).lower()


def preferred_ram_brand(part: Part) -> str:
    """Recognized module maker, never the supplier of an incidental memory IC."""
    return recognized_brand(part, 'ram')


def cpu_vendor(part: Part) -> str:
    name = _names(part)
    if _INTEL.search(name):
        return 'intel'
    return 'amd' if _AMD.search(name) else str(part.get('vendor') or '').lower()


def intel_generation(part: Part) -> int:
    name = _names(part)
    if _CORE_ULTRA_200.search(name):
        return _CORE_ULTRA_GENERATION
    return max((int(model[:2]) for model in _CORE_MODEL.findall(name)
                if len(model) == 5 and model[:2] in _CORE_GENERATIONS), default=0)


def cpu_allowed(part: Part) -> bool:
    """Whether a processor is recent enough: any Ryzen, or Intel from the 13th generation."""
    vendor = cpu_vendor(part)
    if vendor == 'intel':
        return intel_generation(part) >= 13
    # A legacy Intel socket cannot become AMD through stale name matching.
    return vendor == 'amd' and not str(part.get('socket', '')).upper().startswith('LGA')


def cpu_preference(part: Part, mode: str) -> float:
    if cpu_vendor(part) == 'amd':
        return AMD_GAMING_PREFERENCE if mode == 'game' else 0.0
    generation = intel_generation(part)
    return CORE_ULTRA_PREFERENCE if generation >= _CORE_ULTRA_GENERATION else 0.015 if generation == 14 else 0.0


def gpu_product_band(part: Part) -> str:
    name = _names(part)
    return next((band for band, families in _GPU_BANDS if families.search(name)), 'unknown')


def gpu_preference(part: Part) -> float:
    return _GPU_BAND_PREFERENCE[gpu_product_band(part)]


def storage_preference(part: Part) -> float:
    name = f'{_names(part)} {str(part.get("interface") or "").lower()}'
    if 'sata' in name:
        return 0.01 if _M2.search(name) else 0.0
    return 0.07 if 'nvme' in name or _M2.search(name) else 0.0


def build_preference(parts: Mapping[str, Part], mode: str) -> float:
    return cpu_preference(parts['cpu'], mode) + gpu_preference(parts['gpu'])
