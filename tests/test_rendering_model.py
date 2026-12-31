"""What upscaling and frame generation change, as learned from measured pairs."""
import unittest
from unittest.mock import patch

from pcbuilder.catalogs.part_catalog import CATALOGS
from pcbuilder.performance import rendering_model as model
from pcbuilder.performance.graphics_estimates import graphics_scenarios

NVIDIA, AMD = {'id': 'gpu_rtx5070', 'name': 'GeForce RTX 5070'}, {'id': 'gpu_rx9070', 'name': 'Radeon RX 9070'}


def native(average, **changes):
    return {'fps_by_option': {'high': average}, 'fps_range_by_option': {'high': {'min': average, 'max': average}},
            'fps_source': 'benchmark_calibrated', 'bottleneck': {}, **changes}


def modes(gpu, game, resolution, fps):
    return {row['id']: row for row in graphics_scenarios(gpu, {}, game, resolution, fps, lambda _: 1)}


class RenderingModelTests(unittest.TestCase):
    def test_upscaling_gains_little_where_the_processor_limits(self):
        free = model.upscaling(100, NVIDIA, 'cyberpunk2077', '1440', 'DLSS', 1000).fps
        limited = model.upscaling(100, NVIDIA, 'cyberpunk2077', '1440', 'DLSS', 104).fps
        self.assertGreater(free, 115)
        self.assertTrue(100 <= limited <= 104)

    def test_unknown_processor_limit_leaves_the_gain_of_the_card(self):
        unlimited = model.upscaling(60, NVIDIA, 'alan_wake2', '2160', 'DLSS').fps
        self.assertAlmostEqual(unlimited, model.upscaling(60, NVIDIA, 'alan_wake2', '2160', 'DLSS', 100000).fps, places=3)

    def test_technologies_belong_to_their_vendor(self):
        self.assertIsNone(model.upscaling(60, AMD, 'cyberpunk2077', '1440', 'DLSS', 200))
        self.assertIsNone(model.upscaling(60, NVIDIA, 'cyberpunk2077', '1440', 'FSR', 200))
        self.assertIsNone(model.frame_generation(60, AMD, 'cyberpunk2077', '1440', 'DLSS', 2, 200))

    def test_generated_frames_cost_time_on_every_card(self):
        for row in CATALOGS['gpu']:
            if not row['id'].startswith('gpu_rtx'):
                continue
            for game in model.load_model()['games']:
                for resolution in ('1080', '1440', '2160'):
                    for rendered in (30, 60, 144):
                        two, four = (model.frame_generation(rendered, row, game, resolution, 'DLSS', factor, 400).fps for factor in (2, 4))
                        self.assertTrue(rendered <= two < 2 * rendered)
                        self.assertLessEqual(four, 2 * two)
                        self.assertGreaterEqual(four, two)

    def test_generated_frames_do_not_multiply_the_low(self):
        outlook = {'avg_fps': 80, 'low1_fps': 62, 'uncertainty': .1, 'low1_uncertainty': .13, 'processor_limit': 200, 'low1_processor_effect': -.1}
        rows = modes(NVIDIA, 'cyberpunk2077', '1440', native(80, high_setting_outlook=outlook))
        self.assertGreater(rows['mfg4']['avg_fps'], 2 * rows['upscale']['avg_fps'])
        for name in ('upscale', 'fg2', 'mfg4'):
            row = rows[name]
            self.assertTrue(row['low1_range']['min'] < row['low1_fps'] < row['low1_range']['max'], name)
            self.assertLess(row['low1_fps'], min(row['avg_fps'], 1.4 * 62), name)

    def test_modes_without_a_native_low_have_none(self):
        rows = modes(NVIDIA, 'cyberpunk2077', '1440', native(80, high_setting_outlook={'avg_fps': 80, 'low1_fps': None}))
        self.assertTrue(all(rows[name].get('low1_fps') is None for name in ('upscale', 'fg2', 'mfg4')))

    def test_measured_lows_with_generated_frames_are_met_on_average(self):
        import gzip
        import json
        import math
        import statistics
        data = json.loads(gzip.decompress((model.MODEL_PATH.parent / 'frame_rate_training.json.gz').read_bytes()))
        pairs = data['rendering']['generated_lows']
        self.assertGreater(len(pairs), 150)
        for technology, factor in (('DLSS', 4), ('FSR', 2)):
            errors = [math.log(model.generated_low(row['fps'] / factor, row['native_low'] / row['native'], technology, factor)[0] / row['low'])
                      for row in pairs if (row['tech'], row['factor']) == (technology, factor)]
            self.assertLess(abs(statistics.median(errors)), .03)

    def test_tests_with_ray_tracing_do_not_set_the_cost_without_it(self):
        # Hogwarts Legacy was only measured with ray tracing. Its cost once made generated frames slower than none.
        rendered = model.upscaling(130, NVIDIA, 'hogwarts_legacy', '1440', 'DLSS', 250).fps
        self.assertGreater(model.frame_generation(rendered, NVIDIA, 'hogwarts_legacy', '1440', 'DLSS', 2, 250).fps, 1.08 * rendered)

    def test_games_without_pairs_use_the_general_effect_and_are_less_certain(self):
        known, unknown = (model.upscaling(60, NVIDIA, game, '1440', 'DLSS', 300) for game in ('cyberpunk2077', 'no_such_game'))
        self.assertGreater(known.measurements, 0)
        self.assertEqual(0, unknown.measurements)
        self.assertTrue(unknown.sources)
        self.assertGreater(unknown.uncertainty, known.uncertainty)

    def test_measurement_of_a_review_proves_support(self):
        with patch('pcbuilder.performance.graphics_estimates.feature_support', return_value={}):
            self.assertIn('upscale', modes(NVIDIA, 'kingdom_come_deliverance2', '1440', native(100)))
            self.assertNotIn('upscale', modes(NVIDIA, 'terraria', '1440', native(100)))

    def test_explicit_absence_of_support_wins(self):
        listed = {'cyberpunk2077': {'dlss': False, 'fg': False, 'mfg': False, 'matched_name': 'Cyberpunk 2077'}}
        with patch('pcbuilder.performance.graphics_estimates.feature_support', return_value=listed):
            self.assertNotIn('upscale', modes(NVIDIA, 'cyberpunk2077', '1440', native(100)))

    def test_reviewed_features_add_to_the_lists_of_the_makers(self):
        self.assertIn('upscale', modes(AMD, 'neverness_to_everness', '1440', native(80)))
        self.assertIn('mfg4', modes(NVIDIA, 'neverness_to_everness', '1440', native(80)))
        self.assertNotIn('upscale', modes(AMD, 'arknights_endfield', '1440', native(80)))

    def test_game_without_a_native_option_gains_nothing_from_upscaling(self):
        for card in (NVIDIA, AMD):
            rows = modes(card, 'silver_palace', '2160', native(80, high_setting_outlook={'avg_fps': 80, 'uncertainty': .1}))
            self.assertEqual(80, rows['upscale']['avg_fps'])
            self.assertIn('게임 기본값', rows['upscale']['label'])
            self.assertTrue(80 < rows['fg2']['avg_fps'] < 160)

    def test_frame_limit_of_a_game_holds_for_rendered_frames(self):
        fps = native(60, frame_cap=60, high_setting_outlook={'avg_fps': 90, 'uncertainty': .1})
        rows = modes(NVIDIA, 'cyberpunk2077', '1440', fps)
        self.assertEqual(60, rows['upscale']['avg_fps'])
        self.assertLessEqual(rows['fg2']['render_fps'], 60)
        self.assertLessEqual(rows['upscale']['range']['max'], 60)

    def test_ranges_contain_their_estimate(self):
        rows = modes(NVIDIA, 'cyberpunk2077', '1440', native(80, high_setting_outlook={'avg_fps': 80, 'uncertainty': .1}))
        for name in ('upscale', 'fg2', 'mfg4'):
            self.assertTrue(rows[name]['range']['min'] < rows[name]['avg_fps'] < rows[name]['range']['max'], name)
            self.assertTrue(rows[name]['source_url'].startswith('https://'), name)


if __name__ == '__main__':
    unittest.main()
