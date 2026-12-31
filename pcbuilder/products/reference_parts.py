"""Which part of the catalogue a product of a shop is an edition of.

Products with the same chip perform alike, whatever their cooler or shop, so a
listing takes the performance of its reference part. A similar model number is
not enough: without an exact match a product has no reference.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any, Dict, List, Optional

from ..catalogs.hardware_facts import processor_in
from ..catalogs.part_catalog import CATALOGS
from ..common.numbers import safe_int
from .graphics_names import gpu_exact_model_key
from .product_metadata import infer_gpu_vram, parse_ram_metadata

Part = Dict[str, Any]

# What a listing may take over from its reference part.
REFERENCE_FIELDS = {
    'cpu': ('perf', 'socket', 'vendor', 'tdp', 'cores', 'threads'),
    'gpu': ('perf_1080', 'perf_1440', 'perf_2160', 'vram', 'tdp', 'vendor'),
    'ram': ('brand', 'type', 'gb', 'speed'),
}
# The names of the catalogue are read again for every listing.
_card_model = lru_cache(maxsize=8192)(gpu_exact_model_key)
_processor_model = lru_cache(maxsize=8192)(processor_in)


def has_model(kind: str, name: Any) -> bool:
    """Whether the name of a processor or graphics card says which model it is."""
    return bool({'gpu': _card_model, 'cpu': _processor_model}[kind](str(name or '')))


def reference_part(kind: str, name: Any) -> Optional[Part]:
    """Return the part of the catalogue with the same performance, or None."""
    find = {'gpu': _reference_gpu, 'cpu': _reference_cpu, 'ram': _reference_ram}.get(kind)
    # Other parts are described by the shop's own specification: copying that
    # of a loosely similar motherboard or drive would be unsafe.
    return find(str(name or ''), CATALOGS[kind]) if find else None


def _reference_gpu(name: str, parts: List[Part]) -> Optional[Part]:
    model = _card_model(name)
    if not model:
        return None
    candidates = [part for part in parts if _card_model(part.get('name')) == model]
    memory = infer_gpu_vram(name)
    if memory:
        candidates = [part for part in candidates if safe_int(part.get('vram'), 0) == memory]
    elif len({part.get('vram') for part in candidates}) > 1:
        return None
    return candidates[0] if candidates else None


def _reference_cpu(name: str, parts: List[Part]) -> Optional[Part]:
    """Suffixes such as K, KF, F, X or X3D make another processor, also when a shop writes "7900 X"."""
    model = _processor_model(name)
    candidates = [part for part in parts if model and _processor_model(part.get('name')) == model]
    return candidates[0] if len(candidates) == 1 else None


def _reference_ram(name: str, parts: List[Part]) -> Optional[Part]:
    """Memory performs by capacity and speed, whatever its brand."""
    wanted = parse_ram_metadata(name)
    if not all(wanted.get(field) for field in ('type', 'gb', 'speed')):
        return None
    return next((part for part in parts if all(part.get(field) == wanted[field] for field in wanted)), None)
