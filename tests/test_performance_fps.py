from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pcbuilder.catalogs.part_catalog import CATALOGS
from pcbuilder.performance import fps, game_database, measurements


class FpsPerformanceTests(unittest.TestCase):
    def setUp(self):
        fps._fps_cache.clear()
        self.addCleanup(fps._fps_cache.clear)

    def test_candidate_preview_only_measures_high_and_matches_full_estimate(self):
        for game in ('cyberpunk2077', 'genshin_impact', 'unknown_game'):
            with self.subTest(game=game):
                args = list(self.conditions())
                args[3] = game
                with patch.object(fps, 'estimate_from_measurements', wraps=fps.estimate_from_measurements) as measurements:
                    preview = fps.estimate_fps_bundle(*args, high_only=True)
                    self.assertEqual(1, measurements.call_count)
                    full = fps.estimate_fps_bundle(*args)
                self.assertEqual({'high'}, set(preview['fps_by_option']))
                for field in ('fps_by_option', 'low1_by_option', 'option_evidence', 'fps_range_by_option', 'bottleneck_by_option'):
                    self.assertEqual(full[field]['high'], preview[field]['high'])
                for field in ('target_fps', 'target_low1_fps', 'bottleneck', 'value_score', 'avg_fps', 'low1_fps'):
                    self.assertEqual(full[field], preview[field])
                self.assertEqual({'low', 'medium', 'high', 'ultra'}, set(full['fps_by_option']))

    def conditions(self):
        return (dict(CATALOGS['gpu'][0]), dict(CATALOGS['cpu'][0]),
                dict(CATALOGS['ram'][-1]), 'cyberpunk2077', '1440', 144, ['rpg'])

    def test_identical_conditions_reuse_compute_and_return_independent_copies(self):
        args = self.conditions()
        with patch.object(fps, 'estimate_from_measurements', return_value=None) as measurements:
            first = fps.estimate_fps_bundle(*args)
            first['fps_by_option']['high'] = -1
            second = fps.estimate_fps_bundle(*args)
        self.assertGreater(second['fps_by_option']['high'], 0)
        self.assertEqual(4, measurements.call_count)

    def test_ram_spec_change_and_snapshot_replacement_invalidate_compute(self):
        args = list(self.conditions())
        self.addCleanup(measurements.load_measurements.cache_clear)  # Or later tests see the empty file.
        with tempfile.TemporaryDirectory() as folder:
            snapshot = Path(folder) / 'benchmarks.json'
            snapshot.write_text('{"measurements": []}', encoding='utf-8')
            with patch.object(game_database, 'SNAPSHOT_PATH', snapshot), \
                 patch.object(game_database, 'load_snapshot', return_value=None), \
                 patch.object(fps, 'estimate_from_measurements', return_value=None) as estimate:
                first = fps.estimate_fps_bundle(*args)
                args[2]['gb'] = 8
                args[2]['speed'] = 2133
                second = fps.estimate_fps_bundle(*args)
                self.assertNotEqual(first['fps_by_option'], second['fps_by_option'])
                snapshot.write_text('{"measurements": [], "revision": 2}', encoding='utf-8')
                fps.estimate_fps_bundle(*args)
                self.assertEqual(12, estimate.call_count)

    def test_batch_checks_the_input_files_once_and_ends_with_the_ranking(self):
        args = self.conditions()
        revisions = iter(range(100))
        with patch.object(fps, 'data_revision', side_effect=lambda: ('revision', next(revisions))) as revision, \
             patch.object(fps, 'estimate_from_measurements', return_value=None) as measurements:
            with self.assertRaises(RuntimeError), fps.estimate_batch():
                with fps.estimate_batch():
                    fps.estimate_fps_bundle(*args)
                fps.estimate_fps_bundle(*args)
                self.assertEqual((1, 4), (revision.call_count, measurements.call_count))
                raise RuntimeError('ranking failed')
            fps.estimate_fps_bundle(*args)
            self.assertEqual((2, 8), (revision.call_count, measurements.call_count))

    def test_products_of_a_shop_perform_as_their_chip_whatever_their_name(self):
        ram, processor = dict(CATALOGS['ram'][-1]), CATALOGS['cpu'][0]
        product = {'id': 'shop_1', 'name': 'ZOTAC GAMING TWIN Edge OC White', 'price': 1}
        cpu = {**processor, **product, 'performance_ref_id': processor['id']}
        for game in ('cyberpunk2077', 'stardew_valley', 'unknown_game'):
            for chip in CATALOGS['gpu']:
                with self.subTest(game=game, gpu=chip['id']):
                    gpu = {**chip, **product, 'performance_ref_id': chip['id']}
                    expected = fps.estimate_fps_bundle(chip, processor, ram, game, '1440', 144, [])
                    actual = fps.estimate_fps_bundle(gpu, cpu, ram, game, '1440', 144, [])
                    for field in ('fps_by_option', 'low1_by_option', 'bottleneck_by_option', 'fps_range_by_option'):
                        self.assertEqual(expected[field], actual[field])

    def test_batch_of_one_thread_does_not_freeze_another_thread(self):
        with patch.object(fps, 'data_revision', return_value='revision'), fps.estimate_batch(), \
             ThreadPoolExecutor(max_workers=1) as pool:
            self.assertEqual('revision', fps._batch.revision)
            self.assertIsNone(pool.submit(lambda: fps._batch.revision).result(timeout=2))


if __name__ == '__main__':
    unittest.main()
