"""Explicit recommendation preferences. These never alter measured FPS."""
import math
import re
from component_quality import recognized_brand

# A selected amount is a target; unlimited mode has no synthetic budget.
BUDGET_HEADROOM = 0.20


def budget_fit_score(total, target):
    if not target:
        return 1.0
    # Never reward spending more just to reach a minimum amount.
    return max(-1.0, 1.0 - max(0, total - target) / (target * 0.35))


# What a tier pays for performance that the target does not need, in points of the
# objective per whole budget: within the tier's own share of it, and beyond that
# share up to the amount that the visitor selected.
_TIER_PRICE_WEIGHTS = {"low": (3.0, 9.0), "mid": (1.0, 6.0), "high": (0.3, 0.3)}


def target_price_fit(total, tier_budget, maximum, tier):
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


def _normal_share_below(value):
    return 0.5 * (1.0 + math.erf(value / math.sqrt(2.0)))


def target_fit(ratio, uncertainty=0.0):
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


def performance_fit(value, target):
    """Prefer meeting a tier's specification, with diminishing excess capacity."""
    ratio = max(0.0, value) / max(1.0, target)
    return min(1.0, ratio) - min(0.8, max(0.0, ratio - 1.0) * 0.6)


def gaming_gpu_target(resolution, refresh, tier):
    # Catalog performance indices, not FPS promises. 4K high-refresh anchors:
    # RTX 5070 Ti / RTX 5080 / RTX 5090 or comparable available hardware.
    if resolution == "2160" and refresh >= 120:
        return {"low": 52.0, "mid": 65.0, "high": 90.0}[tier]
    targets = {
        "1080": {"low": 46.0, "mid": 62.0, "high": 80.0},
        "1440": {"low": 38.0, "mid": 55.0, "high": 74.0},
        "2160": {"low": 32.0, "mid": 48.0, "high": 65.0},
    }
    return targets.get(resolution, targets["1080"])[tier] * (1.18 if refresh >= 144 else 1.08 if refresh >= 120 else 1.0)


def gaming_power_weights(resolution):
    return {"1080": (0.64, 0.24), "1440": (0.70, 0.18), "2160": (0.76, 0.12)}.get(resolution, (0.64, 0.24))


# Points of the objective for a build that is certain to reach the target. They
# outweigh every other preference; the average counts more than the 1% low.
_AVERAGE_TARGET_WEIGHT, _LOW_TARGET_WEIGHT = 7.0, 4.0


def gaming_objective(*, gpu_perf, gpu_target, fps_ratio, low1_ratio,
                     budget_fit, unlimited, ram_gb, cpu_loss, parts,
                     resolution="1080", cpu_price=None, gpu_price=None,
                     uncertainty=0.0, low1_uncertainty=0.0):
    # Selected-game average/1% Low attainment drives the recommendation.
    # Catalog targets are a secondary preference, including for capped games;
    # these utility weights never change the FPS prediction or source data.
    average_fit = target_fit(fps_ratio, uncertainty)
    # Missing low evidence transfers this objective's weight to average
    # attainment. It is neither zero performance nor an invented low FPS.
    low_fit = average_fit if low1_ratio is None else target_fit(low1_ratio, low1_uncertainty)
    shortfall = 1.0 - min(1.0, max(0.0, fps_ratio), max(0.0, fps_ratio if low1_ratio is None else low1_ratio))
    cpu_price = max(0.0, float(parts['cpu'].get('price') or 0) if cpu_price is None else cpu_price)
    gpu_price = max(0.0, float(parts['gpu'].get('price') or 0) if gpu_price is None else gpu_price)
    cpu_share = cpu_price / max(1.0, cpu_price + gpu_price)
    # A soft preference, not a CPU cutoff: meaningful measured FPS/1% Low
    # gains can still justify a faster CPU in CPU-limited games.
    cpu_allowance = {"1080": .35, "1440": .28, "2160": .22}.get(resolution, .35)
    cpu_spending_penalty = min(1.2, max(0.0, cpu_share - cpu_allowance) * 3.0) if gpu_price else 0.0
    score = (_AVERAGE_TARGET_WEIGHT * average_fit
             + _LOW_TARGET_WEIGHT * low_fit
             + 1.6 * min(1.25, max(0.0, gpu_perf) / max(1.0, gpu_target))
             + 0.3 * min(1.0, ram_gb / 32.0)
             - shortfall * min(0.6, max(0.0, cpu_loss - 0.10) * 1.5)
             - cpu_spending_penalty)
    if not unlimited:
        score += 1.4 * budget_fit
    return score + 0.3 * build_preference(parts, "game")

def identity(part):
    return " ".join(str(part.get(k) or "") for k in ("product_name","name")).lower()


def preferred_ram_brand(part):
    """Recognized module maker, never the supplier of an incidental memory IC."""
    return recognized_brand(part, 'ram')


def preferred_ram_candidates(parts):
    """Keep cheap compatible fallbacks; quality is scored on the whole build."""
    return list(parts)

def cpu_vendor(part):
    name=identity(part)
    # Retail names take precedence over stale/inconsistent derived metadata.
    # Avoid matching Korean core counts such as "(8코어/16스레드)" on AMD listings.
    if re.search(r"\bintel\b|인텔|\bcore\b|코어\s*(?:i[3579]|ultra|울트라|프로세서|x|2)",name):return "intel"
    if re.search(r"\bamd\b|\bryzen\b|라이젠",name):return "amd"
    return str(part.get("vendor") or "").lower()

def intel_generation(part):
    name=identity(part)
    if re.search(r"(?:ultra|울트라).*?(?<![0-9])2[0-9]{2}(?:k|kf|f|t)?(?![a-z0-9])",name):
        return 15  # Internal ordering only; public name is Core Ultra 200S.
    models=re.findall(r"(?<![a-z0-9])([0-9]{4,5})(?:kf|k|f|t|s)?(?![a-z0-9])",name)
    generations=[int(n[:2]) for n in models if len(n)==5 and n.startswith(("10","11","12","13","14"))]
    return max(generations,default=0)

def cpu_allowed(part):
    vendor=cpu_vendor(part)
    if vendor=="intel":return intel_generation(part)>=13
    # A legacy Intel socket cannot become AMD through stale name matching.
    if str(part.get("socket","")).upper().startswith("LGA"):return False
    return vendor=="amd"

def cpu_preference(part, mode):
    if cpu_vendor(part)=="amd":return .10 if mode=="game" else 0.0
    return .05 if intel_generation(part)>=15 else .015 if intel_generation(part)==14 else 0.0

def gpu_product_band(part):
    name=identity(part)
    # Auditable product-family preference, not a claim about measured quality.
    if re.search(r"\b(?:suprim|strix|aorus|nitro|trio)\b|hall of fame",name):return "premium"
    if re.search(r"\b(?:phoenix|aero itx|shadow)\b",name):return "entry"
    if re.search(r"\b(?:ventus|dual|prime|eagle|pulse|swift|qick|twin edge|windforce)\b|gaming oc",name):return "preferred"
    return "unknown"

def gpu_preference(part):
    return {"preferred":.06,"unknown":.02,"entry":0.0,"premium":.005}[gpu_product_band(part)]

def storage_preference(part):
    name=identity(part)+" "+str(part.get("interface") or "").lower()
    if "sata" in name:return .01 if re.search(r"m[. ]?2",name) else 0.0
    if "nvme" in name or re.search(r"m[. ]?2",name):return .07
    return 0.0

def build_preference(parts, mode):
    return cpu_preference(parts["cpu"],mode)+gpu_preference(parts["gpu"])+storage_preference(parts["storage"])

def objective_score(base_score, fps_ratio, parts, mode):
    if mode=="game":
        base_score=4.0*min(1.0,fps_ratio)+(1.0 if fps_ratio>=1.0 else 0.0)+.25*base_score
    return base_score+build_preference(parts,mode)
