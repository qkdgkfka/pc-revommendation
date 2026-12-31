"""Catalog payload: reference parts, saved retail products and filter facets."""
from __future__ import annotations

import json
from typing import Any, Dict, Tuple

from .. import runtime as state
from ..catalogs.game_catalog import GAME_OPTIONS
from ..catalogs.part_catalog import CATALOGS
from ..catalogs.work_profiles import WORK_PROFILES
from ..common.cache import MemoryCache
from ..common.files import file_stamp
from ..prices import database, pricing
from ..prices.database import database_stamp
from ..products import product_import
from ..products.graphics_names import gpu_maker_label, GPU_MAKER_LABELS
from ..products.product_filters import enrich as enrich_product
from ..products.product_import import imported_products
from ..shops.market_catalog import saved_products, saved_versions
from ..shops.price_age import freshness_ttl
from ..shops.product_browser import facets_with_saved
from .transport import compress, Document, prepare_document

# Response field that lists the parts of each category.
CATALOG_FIELDS = {
    'gpu': 'gpus', 'cpu': 'cpus', 'ram': 'rams', 'storage': 'storages', 'hdd': 'hdds',
    'mb': 'mbs', 'psu': 'psus', 'case': 'cases', 'software': 'software',
}
_documents = MemoryCache(max_entries=8, max_bytes=16 * 1024 * 1024)


def _data_revision() -> Tuple[Any, ...]:
    """Identify the prices and products that the catalog is made of."""
    return (database_stamp(), state.DB_CACHE.get('_generation', 0),
            file_stamp(product_import.IMPORT_PATH), saved_versions())


def catalog_document(compact: bool = False) -> Document:
    """Return the catalog as JSON, prepared once per data revision."""
    database.ensure_db_cache_loaded()

    def prepare():
        payload = _build_catalog(compact)
        raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        return prepare_document(raw, compress(raw)), freshness_ttl(payload)

    document, _ = _documents.get_or_compute(
        (compact, _data_revision()), prepare,
        ttl=lambda prepared: prepared[1], size=lambda prepared: prepared[0].size)
    return document


def catalog_response(compact: bool = False) -> Dict[str, Any]:
    return json.loads(catalog_document(compact).raw)


def _reference_part(part: Dict[str, Any], kind: str) -> Dict[str, Any]:
    return enrich_product({**part, **pricing.summarize_part(part, kind)}, kind)


def _build_catalog(compact: bool) -> Dict[str, Any]:
    response: Dict[str, Any] = {
        field: [_reference_part(part, kind) for part in CATALOGS[kind]]
        for kind, field in CATALOG_FIELDS.items()
    }
    response.update({
        'gpu_makers': [{'id': key, 'label': gpu_maker_label(key)} for key in GPU_MAKER_LABELS],
        'games': GAME_OPTIONS,
        'work_profiles': [{'id': key, 'label': profile['label'], 'group': profile['group']}
                          for key, profile in WORK_PROFILES.items()],
        'db_loaded': state.DB_CACHE.get('loaded', False),
        'db_summary': state.DB_CACHE.get('summary', {}),
        'filter_facets': {},
    })
    # Retail products extend the browser while the curated reference models keep
    # recommendation/FPS calibration stable. Saved prices retain their age.
    for kind, field in CATALOG_FIELDS.items():
        response['filter_facets'][kind] = facets_with_saved(kind, response[field])
        if not compact:
            _append_unknown(response[field], saved_products(kind))
            _append_unknown(response[field], imported_products(kind))
    response['catalog_sizes'] = {kind: len(response[field]) for kind, field in CATALOG_FIELDS.items()}
    response['reference_catalog_sizes'] = {kind: len(items) for kind, items in CATALOGS.items()}
    return response


def _append_unknown(parts, additions):
    known = {part['id'] for part in parts}
    parts.extend(part for part in additions if part.get('id') not in known)
