from contextlib import ExitStack
import copy
import unittest
from unittest.mock import patch

from backend_patch import patch_saved_products
from pcbuilder.common.cache import MemoryCache
from pcbuilder.prices import pricing
from pcbuilder.web import catalog


class CatalogPerformanceTests(unittest.TestCase):
    def test_identical_catalog_calls_reuse_normalized_parts_and_facets(self):
        catalogs = {kind: [{'id': 'performance_' + kind, 'name': kind}] for kind in catalog.CATALOG_FIELDS}
        with ExitStack() as stack:
            stack.enter_context(patch.object(catalog, '_documents', MemoryCache()))
            stack.enter_context(patch.object(catalog, 'CATALOGS', catalogs))
            stack.enter_context(patch_saved_products())
            stack.enter_context(patch.object(catalog, 'imported_products', return_value=[]))
            stack.enter_context(patch.object(catalog, 'enrich_product', side_effect=lambda part, kind: part))
            summaries = stack.enter_context(patch.object(pricing, 'summarize_part', side_effect=lambda part, kind: {'price': 1}))
            facets = stack.enter_context(patch.object(catalog, 'facets_with_saved', side_effect=lambda kind, rows: {'size': len(rows)}))
            first = catalog.catalog_response()
            expected = copy.deepcopy(first)
            first['gpus'][0]['name'] = 'modified caller copy'
            second = catalog.catalog_response()
        self.assertEqual(expected, second)
        self.assertEqual(9, summaries.call_count)
        self.assertEqual(9, facets.call_count)


if __name__ == '__main__':
    unittest.main()
