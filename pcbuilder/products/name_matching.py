"""Whether two shops, or a shop and the catalogue, mean the same product by their names."""
from __future__ import annotations

import re
from typing import Any, FrozenSet, Set

from .graphics_names import compatible_gpu_price_name, gpu_exact_model_key
from .product_metadata import capacity_mb_from_text, parse_ram_metadata
from .product_parsing import canonical_name, normalize_text

_INTEL_CLASS = re.compile(r'\bi[3579][-\s]*')
_STANDARD = re.compile(r'\b(?:ddr\s*[45]|gddr\s*[567]|gen\s*[345]|pcie\s*[345]|atx)\b')
_QUANTITY = re.compile(r'\b\d+(?:\.\d+)?\s*(?:gb|tb|w|mhz|mt/s)\b')
# CPU numeric models, motherboard chipsets, SSD/case/PSU model codes.
_IDENTIFIER = re.compile(r'\b(?:[a-z]{1,10}\d+[a-z0-9]*|\d{3,5}[a-z]{0,3}(?:3d)?)\b')
_MEMORY_KIT = re.compile(r'\b(\d+)\s*(?:gb)?\s*[x×*]\s*(\d+)\b')
# Editions change price even when the principal model number is shared.
_EDITIONS = (
    {'pro', 'evo', 'plus'}, {'home', 'business'},
    {'fpp', 'dsp', 'oem', 'esd'}, {'bronze', 'gold', 'platinum', 'titanium'},
)


def compatible_price_name(catalog_name: Any, price_name: Any) -> bool:
    """Reject a nearby model or a cheaper capacity/edition of the requested item.

    Retail names may translate brands, so compare the model and material specs
    instead of requiring every word in the English catalog name to appear.
    """
    wanted, listed = canonical_name(catalog_name), canonical_name(price_name)
    if not wanted or not listed:
        return False
    if gpu_exact_model_key(catalog_name):
        return compatible_gpu_price_name(catalog_name, price_name)
    return (_identifiers(wanted) <= _identifiers(listed) and _same_capacity(wanted, listed)
            and _same_output(wanted, listed) and _same_edition(wanted, listed) and _same_windows(wanted, listed))


def _identifiers(name: str) -> Set[str]:
    for pattern in (_INTEL_CLASS, _STANDARD, _QUANTITY):
        name = pattern.sub(' ', name)
    return set(_IDENTIFIER.findall(name))


def _same_capacity(wanted: str, listed: str) -> bool:
    memory = parse_ram_metadata(wanted)
    if not memory.get('type'):
        capacity = capacity_mb_from_text(wanted)
        return not capacity or capacity == capacity_mb_from_text(listed)
    # One module of 16GB is not a kit of two with 8GB each.
    kit, offered_kit = _MEMORY_KIT.search(wanted), _MEMORY_KIT.search(listed)
    if kit and (not offered_kit or kit.groups() != offered_kit.groups()):
        return False
    offered = parse_ram_metadata(listed)
    return all(memory[spec] == offered.get(spec) for spec in ('type', 'gb', 'speed') if memory.get(spec))


def _same_output(wanted: str, listed: str) -> bool:
    watts = re.search(r'\b(\d{3,4})\s*w\b', wanted)
    return not watts or bool(re.search(rf'\b{watts[1]}\s*w\b', listed))


def _same_edition(wanted: str, listed: str) -> bool:
    words, offered = (set(re.findall(r'\b[a-z]+\b', name)) for name in (wanted, listed))
    return all(words & edition in (set(), offered & edition) for edition in _EDITIONS)


def _same_windows(wanted: str, listed: str) -> bool:
    version = re.search(r'windows\s*(\d+)', wanted)
    return not version or bool(re.search(rf'(?:windows|윈도우)\s*{version[1]}\b', listed))


_TRANSLATIONS = {
    '삼성전자': 'samsung', '삼성': 'samsung', '커세어': 'corsair',
    '마이크론': 'crucial', 'micron': 'crucial', 'western digital': 'wd',
    '웨스턴디지털': 'wd', 'sk 하이닉스': 'skhynix', 'sk hynix': 'skhynix',
    'sk하이닉스': 'skhynix', '팀그룹': 'teamgroup', '마이크로닉스': 'micronics',
    '기가바이트': 'gigabyte', '에이수스': 'asus', '애즈락': 'asrock',
    '시소닉': 'seasonic', '인텔': 'intel', '라이젠': 'ryzen',
}


def image_name_tokens(name: Any, part_type: str) -> FrozenSet[str]:
    """Normalize spelling/retail annotations only; never substitute a nearby model."""
    text = normalize_text(name)
    for word, translation in _TRANSLATIONS.items():
        text = text.replace(word, translation)
    # Kit count matters: a 16GB stick is not a 32GB (16x2) kit.
    text = re.sub(r'(\d+)\s*(?:gb|g)?\s*[x×*]\s*(\d+)', r' kit\1x\2 ', text)
    text = re.sub(r'\b(\d+)\s*(gb|tb|w)\b', r'\1\2', text)
    text = re.sub(r'\b(?:nvme|ssd|sata|gen\s*\d|m\.2|정품|벌크)\b', ' ', text)
    text = re.sub(r'\b(ddr[345])[- ]?(\d{4,5})\b', r'\1 \2', text)
    if part_type == 'cpu':
        text = re.sub(r'(?:ryzen|core)[ -]?(?:i?[3579])?', ' ', text)
    if part_type == 'psu':
        # Certifications may be present only in the spec table; the model and
        # ATX revision remain in the identity tokens.
        text = re.sub(r'80\s*(?:plus|\+)|gold|bronze|silver|platinum|titanium', ' ', text)
        text = re.sub(r'atx\s*(\d)\.(\d)', r'atx\1\2', text)
    return frozenset(re.findall(r'[a-z0-9가-힣]+', text))
