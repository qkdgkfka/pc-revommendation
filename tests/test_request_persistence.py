from contextlib import redirect_stdout
import io
import unittest
from unittest.mock import patch

from scripts import precompute_game_predictions

import services as server


class RequestPersistenceTests(unittest.TestCase):
    def test_fps_http_response_does_not_write_prediction_database(self):
        with patch('pcbuilder.performance.game_database.save_predictions') as save:
            response = server.fps_estimate_response({
                'gpu': 'gpu_rtx5070', 'cpu': 'cpu_r5_7600', 'ram': 'ram_32_ddr5',
                'game': 'cyberpunk2077', 'resolution': '1440',
            })
        self.assertTrue(response['fps']['graphics_modes'])
        save.assert_not_called()

    def test_offline_precomputation_can_explicitly_save_scenarios(self):
        gpu = next(p for p in server.GPU_CATALOG if p['id'] == 'gpu_rtx5070')
        game = next(g for g in server.GAME_OPTIONS if g['id'] == 'cyberpunk2077')
        with patch.object(precompute_game_predictions, 'GPU_CATALOG', [gpu]), \
             patch.object(precompute_game_predictions, 'GAME_OPTIONS', [game]), \
             patch.object(precompute_game_predictions, 'save_predictions') as save, redirect_stdout(io.StringIO()):
            precompute_game_predictions.main()
        predictions, revision = save.call_args.args
        self.assertTrue(revision.startswith(precompute_game_predictions.MODEL))
        self.assertEqual(['1080', '1440', '2160'], [conditions['resolution'] for conditions, _ in predictions])
        for conditions, scenarios in predictions:
            self.assertEqual(('gpu_rtx5070', 'cyberpunk2077'), (conditions['gpu'], conditions['game']))
            self.assertEqual('native', scenarios[0]['id'])

    def test_missing_rendering_evidence_never_invents_fg_or_upscale(self):
        empty = {'fg_calibration': [], 'upscale_calibration': [], 'fsr_support': {}}
        with patch('pcbuilder.performance.graphics_estimates.calibration_data', return_value=empty), \
             patch('pcbuilder.performance.rendering_calibration.calibration_data', return_value=empty), \
             patch('pcbuilder.performance.graphics_estimates.graphics_measurements', return_value=()), \
             patch('pcbuilder.performance.rendering_model.load_model', return_value=None), \
             patch('pcbuilder.performance.ray_tracing_estimates.rt_data', return_value={}), \
             patch('pcbuilder.performance.graphics_estimates.feature_support', return_value={'cyberpunk2077': {'dlss': True, 'fg': True, 'mfg': True}}):
            response = server.fps_estimate_response({
                'gpu': 'gpu_rtx5070', 'cpu': 'cpu_r5_7600', 'ram': 'ram_32_ddr5',
                'game': 'cyberpunk2077', 'resolution': '1440',
            })
        modes = {row['id'] for row in response['fps']['graphics_modes'] if row['supported']}
        self.assertEqual({'native'}, modes)
