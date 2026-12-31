"""Check a build that somebody puts together by hand.

The rules are the ones that recommendations follow, so a recommended build
that is changed afterwards is judged in the same way.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from ..hardware.component_compatibility import platform_compatibility
from ..hardware.power_requirements import power_summary, with_known_cables
from ..performance.fps import find_catalog_part
from ..products.product_pages import product_page_key
from ..products.product_specs import with_stated_facts
from ..shops.market_catalog import from_saved_products

Part = Dict[str, Any]
KINDS = ('cpu', 'mb', 'ram', 'gpu', 'psu')
# What the rules read of a product that was never saved on this server.
_TEXTS = ('id', 'performance_ref_id', 'name', 'product_name', 'spec_text', 'vendor', 'socket', 'ram_type', 'type', 'rating')
_NUMBERS = ('tdp', 'gb', 'watt')
_LARGEST_NUMBER = 100_000


@from_saved_products
def _saved_by_page(kind, rows):
    products = with_known_cables(rows, rows) if kind == 'psu' else rows
    return {product_page_key(product['url']): product for product in products}


def _as_sent(raw: Dict[str, Any]) -> Part:
    return {**{field: raw[field] for field in _TEXTS if isinstance(raw.get(field), str)},
            **{field: raw[field] for field in _NUMBERS
               if type(raw.get(field)) in (int, float) and 0 < raw[field] <= _LARGEST_NUMBER}}


def requested_part(kind: str, raw: Any) -> Optional[Part]:
    """Return what is known about a requested product: the saved listing tells more than the interface sends."""
    if isinstance(raw, str):
        raw = {'id': raw}
    if not isinstance(raw, dict):
        return None
    page = product_page_key(raw.get('url'))
    known = _saved_by_page(kind).get(page) if page else find_catalog_part(kind, raw.get('id'))
    if known:
        return known
    sent = _as_sent(raw)
    return with_stated_facts(sent, kind) if sent.get('name') or sent.get('product_name') else None


def compatibility_response(body: Any) -> Dict[str, Any]:
    """Judge as much of a build as has been chosen; None stands for what cannot be judged yet."""
    sent = body.get('parts') if isinstance(body, dict) else None
    if not isinstance(sent, dict):
        raise ValueError('parts required')
    parts = {kind: requested_part(kind, sent.get(kind)) for kind in KINDS}
    cpu, gpu = parts['cpu'], parts['gpu']
    return {
        'compatibility': platform_compatibility(cpu, parts['mb'], parts['ram'], gpu) if cpu and parts['mb'] else None,
        'power': power_summary(cpu, gpu, parts['psu']) if cpu and gpu else None,
    }
