"""Prices are kept day by day, and a short record is only continued with what its model cost."""
from datetime import date, timedelta
from email.message import Message
import gzip
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts import bundle_price_history

from backend_patch import patch_saved_products
from pcbuilder.prices.price_trend import MAX_PRODUCTS, earlier_prices, price_history_response
from pcbuilder.shops import market_catalog, price_history as history
from pcbuilder.web import http

ROOT = Path(__file__).resolve().parents[1]


def page(code):
    return f'https://prod.danawa.com/info/?pcode={code}'


def quote(price, seen='2026-09-14T03:00:00+00:00', code=123, **changes):
    return {'id': f'danawa_cpu_{code}', 'name': 'AMD Ryzen 5 7500F', 'price': price, 'url': page(code),
            'price_checked_at': seen, 'price_source': 'danawa_top_live', **changes}


class PriceFolderCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)

    def write_bundle(self, prices):
        bundle_price_history.write_bundle(self.folder / history.BUNDLED_NAME, prices)

    def known(self, key='danawa:123'):
        return history.price_history(self.folder, [key])[key]


class RecordingTests(PriceFolderCase):
    def test_the_last_price_seen_on_a_day_counts_even_if_it_is_written_first(self):
        history.record_prices(self.folder, [quote(190000, '2026-09-14T09:00:00+00:00')])
        history.record_prices(self.folder, [quote(200000, '2026-09-14T03:00:00+00:00'), quote(210000, '2026-09-13T03:00:00Z')])
        self.assertEqual([('2026-09-13', 210000), ('2026-09-14', 190000)], self.known())

    def test_a_day_is_the_one_at_the_shops(self):
        history.record_prices(self.folder, [quote(1, '2026-09-14T14:59:00+00:00'), quote(2, '2026-09-14T15:00:00+00:00')])
        self.assertEqual([('2026-09-14', 1), ('2026-09-15', 2)], self.known())

    def test_a_product_is_known_by_its_page_whatever_its_link_and_id_look_like(self):
        for product, key in [
            ({'url': 'http://prod.danawa.com/info/?cate=1&pcode=7&keyword=x', 'id': 'other'}, 'danawa:7'),
            ({'url': 'https://www.compuzone.co.kr/product/product_detail.htm?ProductNo=8'}, 'compuzone:8'),
            ({'id': 'danawa_gpu_9', 'url': ''}, 'danawa:9'),
            ({'id': 'gpu_rtx5070', 'url': 'https://search.danawa.com/dsearch.php?query=RTX+5070'}, ''),
            ({'url': 'https://prod.danawa.com.evil.test/info/?pcode=7'}, ''),
            ({}, ''),
        ]:
            with self.subTest(product=product):
                self.assertEqual(key, history.product_key(product))

    def test_a_price_without_a_date_or_a_product_is_left_out(self):
        history.record_prices(self.folder, [quote(1, ''), quote(2, url='', id='cpu_r5_7600')])
        self.assertFalse((self.folder / history.RECORDED_NAME).exists())

    def test_more_products_than_one_statement_accepts(self):
        history.record_prices(self.folder, [quote(1000 + code, code=code) for code in range(1200)])
        known = history.price_history(self.folder, [f'danawa:{code}' for code in range(1200)])
        self.assertEqual([[('2026-09-14', 1000 + code)] for code in range(1200)], list(known.values()))

    def test_products_seen_at_a_shop_are_recorded(self):
        with patch.multiple(market_catalog, DATA_DIR=self.folder, SNAPSHOT_PATH=self.folder / 'snapshot.json',
                            CACHE_PATH=self.folder / 'cache.json'):
            market_catalog.remember_products('cpu', [quote(200000), quote(1, url='https://example.com/')])
        self.assertEqual([('danawa:123', '2026-09-14', 200000)], history.recorded_prices(self.folder))

    def test_a_failure_loses_neither_the_products_nor_the_bundled_prices(self):
        self.write_bundle({'danawa:123': {'2026-09-01': 220000}})
        for damage in (lambda path: path.write_bytes(b'not a database' * 100), lambda path: (path.unlink(), path.mkdir())):
            damage(self.folder / history.RECORDED_NAME)
            with patch.multiple(market_catalog, DATA_DIR=self.folder, SNAPSHOT_PATH=self.folder / 'snapshot.json',
                                CACHE_PATH=self.folder / 'cache.json'), self.assertLogs(history.logger, 'WARNING'):
                market_catalog.remember_products('cpu', [quote(200000)])
                self.assertEqual(200000, market_catalog.saved_products('cpu')[0]['price'])
            with self.assertLogs(history.logger, 'WARNING'):
                self.assertEqual([('2026-09-01', 220000)], self.known())


class BundledHistoryTests(PriceFolderCase):
    def test_own_prices_extend_and_replace_the_bundled_ones(self):
        self.assertEqual([], self.known())
        self.write_bundle({'danawa:123': {'2026-09-14': 1, '2026-09-01': 220000}})
        history.record_prices(self.folder, [quote(200000)])
        self.assertEqual([('2026-09-01', 220000), ('2026-09-14', 200000)], self.known())
        self.assertEqual([], self.known('danawa:124'))

    def test_a_changed_file_is_read_again_and_a_damaged_one_is_reported(self):
        self.write_bundle({'danawa:123': {'2026-09-01': 1}})
        self.assertEqual([('2026-09-01', 1)], self.known())
        path = self.folder / history.BUNDLED_NAME
        for content in (b'broken', gzip.compress(b'[]'), gzip.compress(b'{"prices": {}}')[:-9]):
            path.write_bytes(content)
            with self.subTest(content=content), self.assertLogs(history.logger, 'WARNING'):
                self.assertEqual([], self.known())

    def test_recorded_prices_can_be_added_to_the_bundled_ones(self):
        self.write_bundle({'danawa:123': {'2026-09-01': 220000}, 'danawa:5': {'2026-09-01': 5}})
        history.record_prices(self.folder, [quote(200000), quote(7, code=7)])
        self.assertEqual(4, bundle_price_history.bundle(self.folder))
        (self.folder / history.RECORDED_NAME).unlink()
        self.assertEqual([('2026-09-01', 220000), ('2026-09-14', 200000)], self.known())
        self.assertEqual([('2026-09-01', 5)], self.known('danawa:5'))
        self.assertEqual([('2026-09-14', 7)], self.known('danawa:7'))

    def test_a_damaged_bundle_is_never_replaced_by_a_shorter_one(self):
        path = self.folder / history.BUNDLED_NAME
        path.write_bytes(b'damaged')
        history.record_prices(self.folder, [quote(200000)])
        with self.assertRaises(OSError):
            bundle_price_history.bundle(self.folder)
        self.assertEqual(b'damaged', path.read_bytes())

    def test_the_history_that_comes_with_the_project_is_valid(self):
        prices = bundle_price_history.read_bundle(ROOT / 'data' / history.BUNDLED_NAME)
        self.assertGreater(len(prices), 6000)
        for key, days in prices.items():
            self.assertRegex(key, r'^(danawa|compuzone):\d+$')
            self.assertEqual(sorted(days), list(days), key)
            for day, price in days.items():
                self.assertEqual(day, date.fromisoformat(day).isoformat())
                self.assertIs(int, type(price), key)
                self.assertGreater(price, 0, key)


class EarlierPricesTests(unittest.TestCase):
    """The records are lists of (day, price)."""

    def test_a_short_record_follows_the_usual_price_of_its_model(self):
        others = [[(0, 125), (50, 100), (100, 100)], [(0, 150), (50, 120), (100, 120)], [(0, 100), (50, 80), (100, 80)]]
        self.assertEqual([(0, 125), (50, 100)], earlier_prices([(100, 100)], others))

    def test_a_product_that_costs_more_than_others_of_its_model_did_so_before(self):
        others = [[(0, 125), (100, 100)] for _ in range(3)]
        self.assertEqual([(0, 250)], earlier_prices([(100, 200)], others))

    def test_two_other_products_do_not_make_a_usual_price(self):
        others = [[(0, 100), (100, 80)], [(0, 110), (100, 88)]]
        self.assertEqual([], earlier_prices([(100, 200)], others))
        self.assertEqual([], earlier_prices([(100, 200)], []))

    def test_a_day_with_few_of_the_products_is_left_out(self):
        others = [[(0, 100), (100, 100)] for _ in range(8)] + [[(50, 40), (100, 100)] for _ in range(3)]
        self.assertEqual([(0, 200)], earlier_prices([(100, 200)], others))

    def test_only_the_time_that_is_judged_is_filled(self):
        others = [[(0, 100), (118, 100), (119, 100), (300, 100)] for _ in range(3)]
        self.assertEqual([(119, 200)], earlier_prices([(300, 200)], others))

    def test_a_price_that_is_weeks_old_says_nothing_about_a_day(self):
        others = [[(0, 100), (100, 80)] for _ in range(3)] + [[(20, 100), (100, 80)] for _ in range(2)]
        self.assertEqual([(0, 250)], earlier_prices([(100, 200)], others))


class ResponseTests(PriceFolderCase):
    TODAY = date(2026, 12, 31)

    def setUp(self):
        super().setUp()
        for replacement in (patch.object(market_catalog, 'DATA_DIR', self.folder), patch_saved_products([
            {'id': f'danawa_gpu_{code}', 'url': page(code), 'performance_ref_id': 'gpu_rtx5070'} for code in range(1, 6)
        ])):
            replacement.start()
            self.addCleanup(replacement.stop)

    def write_days(self, prices):
        self.write_bundle({f'danawa:{code}': {(self.TODAY - timedelta(ago)).isoformat(): price for ago, price in days.items()}
                           for code, days in prices.items()})

    @staticmethod
    def ask(*codes):
        return price_history_response({'items': [{'id': f'part-{code}', 'type': 'gpu', 'url': page(code)} for code in codes]})

    def points(self, code):
        return [(point['date'][5:], point['price'], point.get('estimated', False))
                for point in self.ask(code)['results'][0]['points']]

    def test_the_prices_of_every_requested_part_in_order(self):
        self.write_days({1: {0: 100, 90: 120, 40: 110}, 2: {5: 50}})
        self.assertEqual({'results': [
            {'id': 'part-2', 'points': [{'date': '2026-12-26', 'price': 50}]},
            {'id': 'part-9', 'points': []},
            {'id': 'part-1', 'points': [{'date': '2026-10-02', 'price': 120}, {'date': '2026-11-21', 'price': 110},
                                        {'date': '2026-12-31', 'price': 100}]},
        ]}, self.ask(2, 9, 1))

    def test_a_new_product_is_continued_with_marked_prices_of_its_model(self):
        self.write_days({1: {0: 200}, **{code: {0: 80, 60: 100} for code in (2, 3, 4)}})
        self.assertEqual([('11-01', 250, True), ('12-31', 200, False)], self.points(1))

    def test_a_record_that_is_long_enough_stays_as_it_is(self):
        self.write_days({1: {0: 200, 10: 200, 20: 200}, **{code: {0: 80, 60: 100} for code in (2, 3, 4)}})
        self.assertEqual([('12-11', 200, False), ('12-21', 200, False), ('12-31', 200, False)], self.points(1))

    def test_other_models_say_nothing_about_a_product(self):
        self.write_days({7: {0: 200}, **{code: {0: 80, 60: 100} for code in (2, 3, 4)}})
        self.assertEqual([('12-31', 200, False)], self.points(7))

    def test_prices_from_before_the_judged_time_stay_ahead_of_the_estimated_ones(self):
        self.write_days({1: {0: 200, 200: 300}, **{code: {0: 80, 60: 100} for code in (2, 3, 4)}})
        self.assertEqual([('06-14', 300, False), ('11-01', 250, True), ('12-31', 200, False)], self.points(1))

    def test_unusable_requests_are_answered_without_prices(self):
        for body in (None, [], {}, {'items': None}, {'items': 'text'}, {'items': [None, 1, 'text', []]}):
            with self.subTest(body=body):
                self.assertEqual({'results': []}, price_history_response(body))
        for item in ({}, {'id': ['x'], 'type': {}, 'url': ['x']}, {'id': 'x', 'type': 'unknown', 'url': 'http://[::1'}):
            with self.subTest(item=item):
                self.assertEqual({'results': [{'id': item.get('id'), 'points': []}]}, price_history_response({'items': [item]}))
        self.assertEqual(MAX_PRODUCTS, len(self.ask(*range(MAX_PRODUCTS + 5))['results']))

    def test_request_over_http(self):
        self.write_days({1: {0: 100}})
        body = json.dumps({'items': [{'id': 'x', 'type': 'gpu', 'url': page(1)}]}).encode()
        handler = http.Handler.__new__(http.Handler)
        handler.path, handler.headers = '/api/price-history', Message()
        handler.headers['Content-Length'], handler.headers['Content-Type'] = str(len(body)), 'application/json'
        handler.rfile, handler.wfile = io.BytesIO(body), io.BytesIO()
        handler.send_response, handler.send_header, handler.end_headers = Mock(), Mock(), Mock()
        handler.do_POST()
        handler.send_response.assert_called_once_with(200)
        self.assertEqual({'results': [{'id': 'x', 'points': [{'date': '2026-12-31', 'price': 100}]}]},
                         json.loads(handler.wfile.getvalue()))


if __name__ == '__main__':
    unittest.main()
