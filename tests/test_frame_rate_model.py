"""The learned frame rates: looked up without a numerical library, and never beyond what they know."""
import gzip
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pcbuilder.catalogs.game_catalog import GAME_OPTIONS
from pcbuilder.catalogs.part_catalog import CATALOGS
from pcbuilder.performance import fps, frame_rate_model
from pcbuilder.performance.frame_rate_model import predict

RAM = {'gb': 32, 'type': 'DDR5', 'speed': 6000}


def part(kind, identifier):
    return next(row for row in CATALOGS[kind] if row['id'] == identifier)


class FrameRateModelTests(unittest.TestCase):
    def setUp(self):
        self.gpu, self.cpu = part('gpu', 'gpu_rtx5070'), part('cpu', 'cpu_r7_9800x3d')

    def test_every_game_and_part_of_the_catalogue_has_limits(self):
        model = frame_rate_model.load_model()
        self.assertEqual({game['id'] for game in GAME_OPTIONS}, set(model['games']))
        self.assertEqual([row['id'] for row in CATALOGS['gpu']], model['cards'])
        self.assertEqual([row['id'] for row in CATALOGS['cpu']], model['processors'])

    def test_result_stays_below_both_limits(self):
        for game in ('cyberpunk2077', 'valorant', 'terraria'):
            for cpu in CATALOGS['cpu']:
                result = predict(game, self.gpu, cpu, RAM, '1080', 'high')
                self.assertLess(result.average, min(result.card_limit, result.processor_limit))
                self.assertTrue(0 <= result.processor_share <= 1)

    def test_more_pixels_or_better_settings_are_never_faster(self):
        for game in frame_rate_model.load_model()['games']:
            rates = [[predict(game, self.gpu, self.cpu, RAM, resolution, preset).average
                      for preset in ('low', 'medium', 'high', 'ultra')] for resolution in ('1080', '1440', '2160')]
            for row in [*rates, *zip(*rates)]:
                self.assertEqual(sorted(row, reverse=True), list(row), game)

    def test_games_without_measurements_are_less_certain(self):
        known, unknown = (predict(game, self.gpu, self.cpu, RAM, '1440', 'high') for game in ('cyberpunk2077', 'terraria'))
        self.assertGreater(known.measurements, 0)
        self.assertTrue(known.sources[0]['url'].startswith('https://'))
        self.assertLess(known.low1, known.average)
        self.assertEqual((0, 0), (unknown.measurements, unknown.low1_measurements))
        self.assertGreater(unknown.uncertainty, known.uncertainty)
        self.assertTrue(.5 * unknown.average < unknown.low1 < .95 * unknown.average)
        self.assertGreater(unknown.low1_uncertainty, known.low1_uncertainty)

    def test_lows_stay_below_the_average_and_in_the_order_of_the_presets(self):
        for game in frame_rate_model.load_model()['games']:
            for card in ('gpu_rtx5060', 'gpu_rtx5090', 'gpu_rx9070xt'):
                results = [predict(game, part('gpu', card), self.cpu, RAM, '1440', preset) for preset in ('low', 'medium', 'high', 'ultra')]
                lows = [result.low1 for result in results]
                self.assertTrue(all(0 < result.low1 < result.average for result in results), game)
                self.assertTrue(all(lighter >= heavier - 1e-9 for lighter, heavier in zip(lows, lows[1:])), game)

    def test_low_of_a_game_that_one_site_measured_follows_its_measurements(self):
        # Its only site finds low ratios in other games, which once raised the 1% low of this one to the average.
        result = predict('monster_hunter_wilds', self.gpu, part('cpu', 'cpu_r7_7700'), RAM, '1440', 'ultra')
        self.assertAlmostEqual(.785, result.low1 / result.average, delta=.06)

    def test_every_preset_shows_a_low_and_says_where_it_comes_from(self):
        for game, method in (('cyberpunk2077', 'interpolated'), ('terraria', 'cross_game')):
            result = fps.estimate_fps_bundle(self.gpu, part('cpu', 'cpu_r5_7600'), RAM, game, '1440', 60, ['rpg'])
            for preset, evidence in result['option_evidence'].items():
                self.assertEqual(method, evidence['low1_method'])
                self.assertLess(evidence['low1_range']['min'], result['low1_by_option'][preset])
                self.assertEqual(1, sum('1% Low' in note for note in evidence['notes']))

    def test_unknown_part_game_or_condition_has_no_prediction(self):
        self.assertIsNone(predict('no_such_game', self.gpu, self.cpu, RAM, '1440', 'high'))
        self.assertIsNone(predict('pubg', {'id': 'gpu_unknown'}, self.cpu, RAM, '1440', 'high'))
        self.assertIsNone(predict('pubg', self.gpu, {}, RAM, '1440', 'high'))
        self.assertIsNone(predict('pubg', self.gpu, self.cpu, RAM, '4320', 'high'))

    def test_faster_memory_helps_only_where_the_processor_limits(self):
        cpu, slow = part('cpu', 'cpu_r5_7600'), dict(RAM, speed=4800)
        gain = lambda resolution: (predict('valorant' if resolution == '1080' else 'alan_wake2', self.gpu, cpu, RAM, resolution, 'high').average
                                   / predict('valorant' if resolution == '1080' else 'alan_wake2', self.gpu, cpu, slow, resolution, 'high').average)
        self.assertGreater(gain('1080'), 1.02)
        self.assertLess(gain('2160'), 1.005)

    def test_damaged_model_falls_back_to_the_previous_estimate(self):
        def estimate():
            return fps.estimate_fps_bundle(self.gpu, part('cpu', 'cpu_r5_7600'), RAM, 'cyberpunk2077', '1440', 60, ['rpg'])
        self.addCleanup(frame_rate_model.clear_caches)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'model.json'
            path.write_text('{"cards": ', encoding='utf-8')
            with patch.object(frame_rate_model, 'MODEL_PATH', path):
                frame_rate_model.clear_caches()
                self.assertIsNone(frame_rate_model.load_model())
                result = estimate()
        self.assertGreater(result['fps_by_option']['high'], 0)
        self.assertNotIn('learned_measurements', result['option_evidence']['high'])

    def test_exact_measurements_are_returned_unchanged(self):
        result = fps.estimate_fps_bundle(self.gpu, self.cpu, RAM, 'alan_wake2', '2160', 60, ['horror'])
        self.assertEqual('measured_benchmark', result['fps_source'])
        self.assertEqual(33.0, result['fps_by_option']['high'])

    def test_range_covers_the_usual_error(self):
        result = fps.estimate_fps_bundle(self.gpu, part('cpu', 'cpu_r5_7600'), RAM, 'cyberpunk2077', '1440', 60, ['rpg'])
        evidence, value = result['option_evidence']['high'], result['fps_by_option']['high']
        self.assertEqual('hidden_measurement_error', evidence['range_method'])
        self.assertAlmostEqual(math.log(evidence['range']['max'] / value), math.log(value / evidence['range']['min']), places=2)

    def test_model_belongs_to_the_stored_training_data(self):
        import hashlib
        from pcbuilder.performance import rendering_model
        checksum = hashlib.sha256((frame_rate_model.MODEL_PATH.parent / 'frame_rate_training.json.gz').read_bytes()).hexdigest()
        for path in (frame_rate_model.MODEL_PATH, rendering_model.MODEL_PATH):
            self.assertEqual(checksum, json.loads(path.read_text(encoding='utf-8'))['training_sha256'])

    def test_every_result_of_a_review_site_is_learned_once(self):
        data = json.loads(gzip.decompress((frame_rate_model.MODEL_PATH.parent / 'frame_rate_training.json.gz').read_bytes()))
        columns = [data['fields'].index(name) for name in ('site', 'game', 'gpu', 'cpu', 'resolution', 'preset', 'speed', 'fps')]
        results = [tuple(row[column] for column in columns) for row in data['rows']]
        self.assertEqual(len(set(results)), len(results))

    def test_fast_parts_are_not_held_at_the_frame_limit_of_a_review(self):
        for game, limit in (('rocket_league', 250), ('control', 240)):  # The highest rates that the review could show.
            fast = predict(game, part('gpu', 'gpu_rtx5090'), self.cpu, RAM, '1080', 'low')
            self.assertGreater(fast.average, 1.1 * limit, game)


if __name__ == '__main__':
    unittest.main()
