"""Which prices a lookup answers with, and what stays when the price database cannot be read."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from pcbuilder import runtime
from pcbuilder.prices import database, pricing
from pcbuilder.products.product_specs import normalize_specs
from pcbuilder.shops import quote_rules, retail


def offer(name, url, price=119000):
    return {'name': name, 'price': price, 'url': url, 'shop': 'Danawa', 'price_source': 'danawa_live',
            'price_status': 'verified', 'price_checked_at': datetime.now(timezone.utc).isoformat()}


class PriceDatabaseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'pc.db'
        for name, value in (('DB_PATH', self.path), ('DB_CACHE', {})):
            replaced = patch.object(runtime, name, value)
            replaced.start()
            self.addCleanup(replaced.stop)

    def components(self):
        with closing(sqlite3.connect(self.path)) as conn:
            return conn.execute('SELECT type, name FROM components').fetchall()

    def test_hard_disk_offers_are_quotes_of_their_own_category(self):
        name = 'Seagate BarraCuda 4TB'
        hard_disk, solid_state = ('https://prod.danawa.com/info/?pcode=1&cate=' + category for category in ('1131401', '112760'))
        self.assertTrue(quote_rules.retail_quote_valid('hdd', name, offer(name, hard_disk)))
        self.assertFalse(quote_rules.retail_quote_valid('hdd', name, offer(name, solid_state)))

        page = {'status': 'live', 'items': [offer(name, hard_disk)], 'source_url': 'https://search.danawa.com/'}
        with patch.object(retail, 'market_source_page', return_value=page):
            self.assertEqual(119000, retail.fetch_market_top_product(name, 'hdd')['price'])

    def test_other_names_of_a_kind_do_not_create_a_second_component(self):
        name = 'Samsung DDR5-5600 32GB'
        found = offer(name, 'https://prod.danawa.com/info/?pcode=2&cate=112752')
        with patch.object(retail, 'fetch_market_top_product', return_value=found) as search:
            for kind in ('ram', 'memory', 'RAM'):
                self.assertEqual(119000, pricing.price_lookup_response({'items': [{'name': name, 'type': kind}]})['results'][0]['price'])
        self.assertEqual('ram', search.call_args.args[1])
        self.assertEqual([('RAM', name)], self.components())

    def test_unsafe_links_of_a_request_are_not_repeated(self):
        item = {'name': 'Unknown part', 'type': 'cpu', 'price': 5000,
                'url': 'javascript:alert(1)', 'image_url': 'https://evil.example/pixel.gif'}
        with patch.object(retail, 'fetch_market_top_product', return_value=None):
            for respond in (pricing.price_lookup_response, pricing.product_search_response):
                row = respond({'items': [item]})['results'][0]
                self.assertTrue(row['url'].startswith('https://search.danawa.com/'), row['url'])
                self.assertTrue(row['image_url'].startswith('/api/part-image?'), row['image_url'])

    def test_unreadable_database_keeps_the_previous_prices(self):
        database.create_tables(self.path)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("INSERT INTO components(type, name) VALUES ('GPU', 'first')")
        database.ensure_db_cache_loaded()

        stamp = ('replaced',)
        with patch.object(database, 'database_stamp', return_value=stamp), \
                patch.object(database, '_read_snapshot', side_effect=sqlite3.OperationalError('database is locked')) as read:
            with self.assertLogs('pcbuilder.prices.database', 'WARNING'):
                database.ensure_db_cache_loaded()
            database.ensure_db_cache_loaded()
            self.assertEqual(1, read.call_count)  # A busy database is not asked again at once.
            self.assertEqual(['first'], [row['name'] for row in runtime.DB_CACHE['components']])

            runtime.DB_CACHE['_retry_at'] = 0
            with self.assertLogs('pcbuilder.prices.database', 'WARNING'):
                database.ensure_db_cache_loaded()
            self.assertEqual(2, read.call_count)


class HostileSpecificationTests(unittest.TestCase):
    def test_impossible_numbers_leave_the_specification_unknown(self):
        for spec in ('DDR5 / 램개수: 0개 / 32GB', 'DDR5 / 32GB x 0', 'DDR5 / ' + '9' * 1900 + 'GB x 9',
                     'DDR5 / ' + '9' * 400 + 'GB', 'DDR5 / 0개 / ' + '9' * 1900 + 'MHz'):
            with self.subTest(spec=spec[:40]):
                specs = normalize_specs({'name': 'Memory 32GB', 'spec_text': spec}, 'ram')
                self.assertNotIn('kit', specs)

    def test_one_unreadable_listing_is_reported_and_skipped(self):
        with self.assertLogs('pcbuilder.products.product_specs', 'WARNING'):
            self.assertEqual({}, normalize_specs({'name': 'Memory', 'spec_text': '9' * 400 + 'GB'}, 'ram'))


if __name__ == '__main__':
    unittest.main()
