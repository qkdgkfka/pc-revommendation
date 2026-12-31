"""Predict the frame rate of a build from what was learned from thousands of measurements.

A frame needs work of the graphics card and of the processor. Either could
deliver a frame rate of its own, and the slower one limits the game, with a
smooth transition where both take about as long. `scripts/train_frame_rate_model.py`
learns these two limits for every part and game of the catalogue and stores them
in `data/frame_rate_model.json`. The server only looks them up and combines them,
so that it needs no numerical library, and a ranking can compare all processors
with all cards.
"""
from __future__ import annotations

from functools import lru_cache
import json
import math
from typing import Any, Dict, NamedTuple, Optional, Tuple

from ..common.numbers import safe_float
from ..paths import DATA_DIR
from ..products.product_parsing import normalize_text

MODEL_PATH = DATA_DIR / 'frame_rate_model.json'

Part = Dict[str, Any]


class Prediction(NamedTuple):
    average: float
    low1: float
    uncertainty: float  # The standard deviation of the logarithm of the average.
    low1_uncertainty: float
    card_limit: float
    processor_limit: float
    processor_share: float  # How much the processor limits the frame rate, from 0 to 1.
    low1_processor_effect: float  # How log(1% low / average) changes from no to full limit by the processor.
    low1_measurements: int  # How many 1% lows of this game were measured. Without any, other games tell the usual one.
    measurements: int  # How many measurements of this game the prediction has learned from.
    sources: Tuple[Dict[str, str], ...]  # The review sites that published them.


@lru_cache(maxsize=1)
def load_model() -> Optional[Dict[str, Any]]:
    """Read the learned limits, or return None where they are missing or damaged."""
    try:
        model = json.loads(MODEL_PATH.read_text(encoding='utf-8'))
        model['card_index'] = {identifier: i for i, identifier in enumerate(model['cards'])}
        model['processor_index'] = {identifier: i for i, identifier in enumerate(model['processors'])}
        model['usual_low'], model['low_errors']['game']  # Without them the file is from an older training.
        model['condition_index'] = {
            (resolution, preset): i * len(model['presets']) + j
            for i, resolution in enumerate(model['resolutions']) for j, preset in enumerate(model['presets'])}
        return model
    except (OSError, ValueError, KeyError, TypeError):
        return None


def clear_caches() -> None:
    load_model.cache_clear()


def _identifier(part: Part) -> str:
    return part.get('performance_ref_id') or part.get('id') or ''


def _memory_effect(model: Dict[str, Any], processor: int, ram: Part) -> float:
    """Return how the speed of the memory changes the limit of a processor, as a logarithm.

    The learned limits hold for the memory that a processor is usually tested
    with. Processors with a large cache depend on the memory less than others.
    """
    memory = model['memory']
    usual = memory['usual_speed'][processor]
    speed = safe_float(ram.get('speed'), 0.0) or (3200.0 if normalize_text(ram.get('type')) == 'ddr4' else usual)
    return memory['large_cache_effect' if 'x3d' in model['processors'][processor] else 'effect'] * math.log2(speed / usual)


def _low_ratio(model: Dict[str, Any], learned: Dict[str, Any], card: int, processor: int, condition: int,
               processor_share: float) -> float:
    """Return log(1% low / average), by the usual one of all games where nobody measured the lows of this game."""
    low = learned['low'] or model['usual_low']
    resolution, preset = divmod(condition, len(model['presets']))
    ratio = low['preset'][preset] + low['processor'][processor] + low['processor_share'] * processor_share
    if model['card_memory'][card] <= 8:
        ratio += model['small_card_low'][model['resolutions'][resolution]]
    return min(0.0, ratio / 1000.0)


def _combine(model: Dict[str, Any], learned: Dict[str, Any], card: int, processor: int, condition: int,
             ram: Part) -> Tuple[float, float, float, float]:
    """Return the average, both limits as logarithms, and how much the processor limits the frame rate."""
    # Limits are stored as thousandths of a natural logarithm.
    card_limit = learned['card'][card][condition] / 1000.0
    processor_limit = learned['processor'][processor][condition] / 1000.0 + _memory_effect(model, processor, ram)
    # A smooth minimum: with equal limits the build stays about a tenth below both.
    exponent = model['exponent']
    lead = max(-700.0, min(700.0, exponent * (processor_limit - card_limit)))
    return (card_limit - math.log1p(math.exp(-lead)) / exponent, card_limit, processor_limit, 1.0 / (1.0 + math.exp(lead)))


def _ordered_low(model: Dict[str, Any], learned: Dict[str, Any], card: int, processor: int, condition: int, ram: Part) -> float:
    """Return the logarithm of the 1% low, never lower for a lighter preset than for a heavier one.

    Lows are noisier than averages. Presets that contradict each other share their mean.
    """
    presets = len(model['presets'])
    first, wanted = condition - condition % presets, condition % presets
    groups = []  # The mean and the size of each run of presets, from the lightest.
    for other in range(first, first + presets):
        average, _, _, share = _combine(model, learned, card, processor, other, ram)
        mean, size = average + _low_ratio(model, learned, card, processor, other, share), 1
        while groups and groups[-1][0] < mean:
            previous, count = groups.pop()
            mean, size = (mean * size + previous * count) / (size + count), size + count
        groups.append((mean, size))
    for mean, size in groups:
        if wanted < size:
            return mean
        wanted -= size
    return groups[-1][0]


def _uncertainty(model: Dict[str, Any], learned: Dict[str, Any], card: int, processor: int,
                 processor_share: float) -> float:
    """Return the usual error on hidden measurements that were as far from the training data as this build."""
    errors = model['errors']
    if not learned['measurements']:
        return errors['game']
    of_card = errors['condition' if card in learned['cards_measured'] else 'card']
    of_processor = errors['condition' if processor in learned['processors_measured'] else 'processor']
    return math.sqrt((1.0 - processor_share) * of_card ** 2 + processor_share * of_processor ** 2)


def predict(game: str, gpu: Part, cpu: Part, ram: Part, resolution: str, preset: str) -> Optional[Prediction]:
    """Return what a build delivers in a game with enough memory, before any frame limit of the game."""
    model = load_model()
    if model is None:
        return None
    learned = model['games'].get(game)
    card, processor = model['card_index'].get(_identifier(gpu)), model['processor_index'].get(_identifier(cpu))
    condition = model['condition_index'].get((resolution, preset))
    if learned is None or card is None or processor is None or condition is None:
        return None
    average, card_limit, processor_limit, processor_share = _combine(model, learned, card, processor, condition, ram)
    low = min(average, _ordered_low(model, learned, card, processor, condition, ram))
    low_error = model['low_errors']['condition' if learned['low'] else 'game']
    uncertainty = _uncertainty(model, learned, card, processor, processor_share)
    return Prediction(
        average=math.exp(average), low1=math.exp(low),
        uncertainty=uncertainty, low1_uncertainty=math.hypot(uncertainty, low_error),
        card_limit=math.exp(card_limit), processor_limit=math.exp(processor_limit),
        processor_share=processor_share, low1_processor_effect=(learned['low'] or model['usual_low'])['processor_share'] / 1000.0,
        low1_measurements=learned['low_measurements'], measurements=learned['measurements'],
        sources=tuple(learned['sources']))
