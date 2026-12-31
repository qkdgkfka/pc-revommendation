"""Predict upscaling and frame generation from what was learned from systems measured with and without them.

`scripts/train_rendering_model.py` learns two quantities per game, card and
resolution, and stores them in `data/rendering_model.json`. Upscaling raises the
frame rate that the card allows, but not the one that the processor allows.
Generating frames costs the card time for every rendered frame. DLSS was learned
on GeForce cards and FSR on Radeon cards, so neither borrows from the other.
"""
from functools import lru_cache
import json
import math
from pathlib import Path
from typing import NamedTuple

MODEL_PATH = Path(__file__).parent / 'data/rendering_model.json'
_PROCESSOR_MARGIN = .03  # A processor allows at least this much more than was reached.


class Estimate(NamedTuple):
    fps: float
    uncertainty: float  # The standard deviation of the logarithm of the change.
    measurements: int  # How many measurements of this feature in this game it has learned from.
    sources: tuple  # The pages of the reviews that measured it, in this game where there are any.


@lru_cache(maxsize=1)
def load_model():
    """Read the learned quantities, or return None where they are missing or damaged."""
    try:
        model = json.loads(MODEL_PATH.read_text(encoding='utf-8'))
        if model['schema_version'] != 1 or '' not in model['games'] or 'generated_lows' not in model:
            return None
        model['resolution_index'] = {resolution: i for i, resolution in enumerate(model['resolutions'])}
        return model
    except (OSError, ValueError, KeyError, TypeError):
        return None


def clear_caches():
    load_model.cache_clear()


def measured_features(game):
    """Return how often each technology was measured with the game, such as {'DLSS': {'upscaling': 9, '2': 4}}."""
    entry = ((load_model() or {}).get('games') or {}).get(game) or {}
    return {technology: entry[technology]['measurements'] for technology in ('DLSS', 'FSR') if game and technology in entry}


def _learned(gpu, game, resolution, technology, quantity, feature):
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
    return (values[position] / 1000, model['exponent'], errors['condition' if count else 'game'], count,
            tuple(entry[technology]['sources'].get(feature) or model['games'][''][technology]['sources'].get(feature, ())))


def _card_limit(rate, processor, exponent):
    """Return the logarithm of the frame rate that the card alone allows, given the one that was reached."""
    return rate - math.log(-math.expm1(-exponent * (processor - rate))) / exponent


def _slower(card, processor, exponent):
    return card - math.log1p(math.exp(min(700, exponent * (card - processor)))) / exponent


def _processor_limit(rate, ceiling):
    limit = math.log(ceiling) if ceiling and ceiling > 0 and math.isfinite(ceiling) else math.inf
    # Without a known limit of the processor, only the card holds the frame rate back.
    return max(rate + _PROCESSOR_MARGIN, min(limit, rate + 5))


def upscaling(native, gpu, game, resolution, technology, processor_ceiling=None):
    """Return what a build reaches with the Quality mode of a technology, or None if nothing was learned for it."""
    learned = _learned(gpu, game, resolution, technology, 'gain', 'upscaling')
    if learned is None or not math.isfinite(native) or native <= 0:
        return None
    gain, exponent, uncertainty, count, sources = learned
    rate = math.log(native)
    processor = _processor_limit(rate, processor_ceiling)
    value = _slower(_card_limit(rate, processor, exponent) + gain, processor, exponent)
    return Estimate(math.exp(value), uncertainty, count, sources)


def frame_generation(rendered, gpu, game, resolution, technology, factor, processor_ceiling=None):
    """Return the displayed frame rate if `factor` frames are shown for each one that is rendered."""
    learned = _learned(gpu, game, resolution, technology, str(factor), str(factor))
    if learned is None or not math.isfinite(rendered) or rendered <= 0:
        return None
    cost, exponent, uncertainty, count, sources = learned
    rate = math.log(rendered)
    processor = _processor_limit(rate, processor_ceiling)
    card = _card_limit(rate, processor, exponent)
    value = _slower(card - math.log1p(math.exp(cost + card)), processor, exponent)
    # No review saw fewer frames than without the generated ones, except on cards that ran out of memory.
    return Estimate(max(rendered, factor * math.exp(value)), uncertainty, count, sources)


def upscaled_low(average, native, native_low, processor_limit, processor_effect):
    """Return the 1% low of an upscaled average. More of the frames then wait for the processor, which is less even."""
    ratio = native_low / native
    model = load_model()
    if model and processor_limit and processor_effect:
        share = [min(1.0, rate / processor_limit) ** model['exponent'] for rate in (native, average)]
        ratio *= math.exp(processor_effect * (share[1] - share[0]))
    return average * min(1.0, ratio)


def generated_low(rendered, low_ratio, technology, factor):
    """Return the 1% low with generated frames and its uncertainty, or None if it was never measured.

    Generated frames cannot hide that the game itself delivered a frame late, so the low follows the rendered rate.
    `low_ratio` is the 1% low as a part of the average without generated frames.
    """
    learned = (load_model() or {}).get('generated_lows') or {}
    level = learned.get('levels', {}).get(technology, {}).get(str(factor))
    if level is None or not 0 < low_ratio <= 1:
        return None
    return min(factor * rendered, rendered * math.sqrt(low_ratio) * math.exp(level / 1000)), learned['error']


def likely_range(value, *uncertainties):
    """Return the limits that nine of ten hidden measurements stayed within."""
    allowance = math.exp(1.645 * math.hypot(*uncertainties))
    return {'min': round(value / allowance, 1), 'max': round(value * allowance, 1)}


def evidence(estimate, technology):
    """Describe the basis of an estimate in the terms of the measured pairs."""
    known = estimate.measurements > 0
    return {
        'calibration_scope': 'same_game' if known else 'cross_game',
        'calibration_sample_count': estimate.measurements,
        'calibration_basis': (f'이 게임의 {technology} 전후 실측 {estimate.measurements}건과 다른 게임의 실측으로 학습' if known
                              else f'다른 게임의 {technology} 전후 실측으로 학습 · 오차가 클 수 있음')}
