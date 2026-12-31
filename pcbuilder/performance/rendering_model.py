"""Predict upscaling and frame generation from what was learned from systems measured with and without them.

`scripts/train_rendering_model.py` learns two quantities per game, card and
resolution, and stores them in `data/rendering_model.json`. Upscaling raises the
frame rate that the card allows, but not the one that the processor allows.
Generating frames costs the card time for every rendered frame. DLSS was learned
on GeForce cards and FSR on Radeon cards, so neither borrows from the other.
"""
from __future__ import annotations

from functools import lru_cache
import json
import math
from typing import Any, Dict, NamedTuple, Optional, Tuple

from ..paths import DATA_DIR

MODEL_PATH = DATA_DIR / 'rendering_model.json'
_PROCESSOR_MARGIN = .03  # A processor allows at least this much more than was reached.


class Estimate(NamedTuple):
    fps: float
    uncertainty: float  # The standard deviation of the logarithm of the change.
    measurements: int  # How many measurements of this feature in this game it has learned from.
    sources: Tuple[str, ...]  # The pages of the reviews that measured it, in this game where there are any.


class _Learned(NamedTuple):
    value: float  # The logarithm of the gain, or the cost of generating frames.
    exponent: float  # How sharply the slower of card and processor sets the frame rate.
    uncertainty: float
    measurements: int
    sources: Tuple[str, ...]


@lru_cache(maxsize=1)
def load_model() -> Optional[Dict[str, Any]]:
    """Read the learned quantities, or return None where they are missing or damaged."""
    try:
        model = json.loads(MODEL_PATH.read_text(encoding='utf-8'))
        if model['schema_version'] != 1 or '' not in model['games'] or 'generated_lows' not in model:
            return None
        model['resolution_index'] = {resolution: i for i, resolution in enumerate(model['resolutions'])}
        return model
    except (OSError, ValueError, KeyError, TypeError):
        return None


def clear_caches() -> None:
    load_model.cache_clear()


def measured_features(game: str) -> Dict[str, Dict[str, int]]:
    """Return how often each technology was measured with the game, such as {'DLSS': {'upscaling': 9, '2': 4}}."""
    entry = ((load_model() or {}).get('games') or {}).get(game) or {}
    return {technology: entry[technology]['measurements'] for technology in ('DLSS', 'FSR') if game and technology in entry}


def _learned(gpu: Dict[str, Any], game: str, resolution: str, technology: str, quantity: str,
             feature: str) -> Optional[_Learned]:
    model = load_model()
    if model is None:
        return None
    entry = model['games'].get(game) or model['games']['']
    values = (entry.get(technology) or {}).get(quantity, {}).get(gpu.get('performance_ref_id') or gpu.get('id'))
    position = model['resolution_index'].get(str(resolution))
    if values is None or position is None:
        return None
    count = entry[technology]['measurements'].get(feature, 0)
    errors = model['errors']['upscaling' if quantity == 'gain' else 'frame generation']
    sources = entry[technology]['sources'].get(feature) or model['games'][''][technology]['sources'].get(feature, ())
    return _Learned(values[position] / 1000, model['exponent'], errors['condition' if count else 'game'], count, tuple(sources))


def _card_limit(rate: float, processor: float, exponent: float) -> float:
    """Return the logarithm of the frame rate that the card alone allows, given the one that was reached."""
    return rate - math.log(-math.expm1(-exponent * (processor - rate))) / exponent


def _slower(card: float, processor: float, exponent: float) -> float:
    """Return the logarithm of the frame rate that both allow together."""
    return card - math.log1p(math.exp(min(700, exponent * (card - processor)))) / exponent


def _processor_limit(rate: float, ceiling: Optional[float]) -> float:
    limit = math.log(ceiling) if ceiling and ceiling > 0 and math.isfinite(ceiling) else math.inf
    # Without a known limit of the processor, only the card holds the frame rate back.
    return max(rate + _PROCESSOR_MARGIN, min(limit, rate + 5))


def upscaling(native: float, gpu: Dict[str, Any], game: str, resolution: str, technology: str,
              processor_ceiling: Optional[float] = None) -> Optional[Estimate]:
    """Return what a build reaches with the Quality mode of a technology, or None if nothing was learned for it."""
    learned = _learned(gpu, game, resolution, technology, 'gain', 'upscaling')
    if learned is None or not math.isfinite(native) or native <= 0:
        return None
    rate = math.log(native)
    processor = _processor_limit(rate, processor_ceiling)
    value = _slower(_card_limit(rate, processor, learned.exponent) + learned.value, processor, learned.exponent)
    return Estimate(math.exp(value), learned.uncertainty, learned.measurements, learned.sources)


def frame_generation(rendered: float, gpu: Dict[str, Any], game: str, resolution: str, technology: str, factor: int,
                     processor_ceiling: Optional[float] = None) -> Optional[Estimate]:
    """Return the displayed frame rate if `factor` frames are shown for each one that is rendered."""
    learned = _learned(gpu, game, resolution, technology, str(factor), str(factor))
    if learned is None or not math.isfinite(rendered) or rendered <= 0:
        return None
    rate = math.log(rendered)
    processor = _processor_limit(rate, processor_ceiling)
    card = _card_limit(rate, processor, learned.exponent)
    value = _slower(card - math.log1p(math.exp(learned.value + card)), processor, learned.exponent)
    # No review saw fewer frames than without the generated ones, except on cards that ran out of memory.
    return Estimate(max(rendered, factor * math.exp(value)), learned.uncertainty, learned.measurements, learned.sources)


def upscaled_low(average: float, native: float, native_low: float, processor_limit: Optional[float],
                 processor_effect: Optional[float]) -> float:
    """Return the 1% low of an upscaled average. More of the frames then wait for the processor, which is less even."""
    ratio = native_low / native
    model = load_model()
    if model and processor_limit and processor_effect:
        share = [min(1.0, rate / processor_limit) ** model['exponent'] for rate in (native, average)]
        ratio *= math.exp(processor_effect * (share[1] - share[0]))
    return average * min(1.0, ratio)


def generated_low(rendered: float, low_ratio: float, technology: str, factor: int) -> Optional[Tuple[float, float]]:
    """Return the 1% low with generated frames and its uncertainty, or None if it was never measured.

    Generated frames cannot hide that the game itself delivered a frame late, so the low follows the rendered rate.
    `low_ratio` is the 1% low as a part of the average without generated frames.
    """
    learned = (load_model() or {}).get('generated_lows') or {}
    level = learned.get('levels', {}).get(technology, {}).get(str(factor))
    if level is None or not 0 < low_ratio <= 1:
        return None
    return min(factor * rendered, rendered * math.sqrt(low_ratio) * math.exp(level / 1000)), learned['error']


def likely_range(value: float, *uncertainties: float) -> Dict[str, float]:
    """Return the limits that nine of ten hidden measurements stayed within."""
    allowance = math.exp(1.645 * math.hypot(*uncertainties))
    return {'min': round(value / allowance, 1), 'max': round(value * allowance, 1)}


def evidence(estimate: Estimate, technology: str) -> Dict[str, Any]:
    """Describe the basis of an estimate in the terms of the measured pairs."""
    known = estimate.measurements > 0
    return {
        'calibration_scope': 'same_game' if known else 'cross_game',
        'calibration_sample_count': estimate.measurements,
        'calibration_basis': (f'이 게임의 {technology} 전후 실측 {estimate.measurements}건과 다른 게임의 실측으로 학습' if known
                              else f'다른 게임의 {technology} 전후 실측으로 학습 · 오차가 클 수 있음')}
