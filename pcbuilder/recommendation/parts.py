"""What a search for builds asks about a single part: what it is, what it costs, and whether it may be recommended."""
from __future__ import annotations

import re
from typing import Any, Container, Dict, Set, Tuple

from ..common.numbers import safe_float
from ..hardware.component_compatibility import memory_facts
from ..prices import pricing
from ..products.graphics_names import gpu_exact_model_key, gpu_maker_normalize
from ..products.product_parsing import canonical_name, normalize_text
from ..products.product_specs import normalize_specs

Part = Dict[str, Any]


class PartPrices:
    """Look up what a part costs, once for all the builds that contain it."""

    def __init__(self) -> None:
        self._known: Dict[Tuple[str, str], int] = {}

    def __call__(self, part: Part, kind: str) -> int:
        key = kind, part_key(part)
        if key not in self._known:
            self._known[key] = pricing.part_price(part, kind)
        return self._known[key]


def part_key(part: Part) -> str:
    return str(part.get('id') or canonical_name(part.get('name')))


def model_key(part: Part, kind: str) -> str:
    """Retail SKUs of the same silicon share one search slot."""
    chip = gpu_exact_model_key(part.get('product_name') or part.get('name')) if kind == 'gpu' else ''
    return chip or part.get('performance_ref_id') or part_key(part)


def memory_key(ram: Part) -> Tuple[str, float, float]:
    """Everything about memory that compatibility and frame rates depend on."""
    return normalize_text(ram.get('type')), safe_float(ram.get('gb')), safe_float(ram.get('speed'))


def memory_platforms(ram: Part) -> Tuple[bool, str, str]:
    """What keeps memory out of some boards: many modules, and the platforms that its seller names."""
    facts = memory_facts(ram)
    return facts.modules > 2, facts.excluded_socket, facts.only_socket


def _is_desktop_part(part: Part, laptop_tags: Set[str]) -> bool:
    tags = {normalize_text(tag) for tag in part.get('tags') or ()}
    return normalize_text(part.get('socket')) != 'bga1744' and not laptop_tags & tags


def is_desktop_cpu(part: Part) -> bool:
    return _is_desktop_part(part, {'mobile', 'u_series', 'low_power'})


def is_desktop_mb(part: Part) -> bool:
    return _is_desktop_part(part, {'mobile', 'u_series'})


def is_recommendable_gpu(part: Part) -> bool:
    """Exclude an old generation, and cards that need a box beside the computer for their power."""
    identity = ' '.join(str(part.get(key) or '') for key in ('id', 'performance_ref_id', 'name', 'product_name'))
    return (not re.search(r'rtx[\s_-]*30\d{2}', identity, re.I)
            and normalize_specs(part, 'gpu').get('power_input') != '외부 전원')


def is_preferred_gpu(part: Part, gpu_pref: str, makers: Container[str] = ()) -> bool:
    """Whether a graphics card has the chip, and comes from one of the makers, that were asked for."""
    return ((gpu_pref == 'ANY' or normalize_text(part.get('vendor')) == normalize_text(gpu_pref))
            and (not makers or gpu_maker_normalize(part.get('name')) in makers))
