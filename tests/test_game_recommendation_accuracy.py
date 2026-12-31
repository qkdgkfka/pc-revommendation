"""Game performance must drive selection before generic catalog targets."""
import math
import unittest
from unittest.mock import patch

from pcbuilder.catalogs.game_catalog import GAME_OPTIONS
from pcbuilder.catalogs.part_catalog import CATALOGS
from pcbuilder.performance import fps_model, games
from pcbuilder.prices import database
from pcbuilder.recommendation.candidates import build_tier_candidates
from pcbuilder.recommendation.policy import gaming_objective, target_fit, target_price_fit
from pcbuilder.recommendation.ranking import tier_component_pools
from pcbuilder.recommendation.request import RecommendationRequest
from pcbuilder.recommendation.tiers import select_ordered_tier_plans, tier_upgrade_quality


class GameRecommendationAccuracyTests(unittest.TestCase):
    def score(self, gpu_perf=100, fps_ratio=1, low1_ratio=1, **overrides):
        arguments = dict(gpu_perf=gpu_perf, gpu_target=100, fps_ratio=fps_ratio,
                         low1_ratio=low1_ratio, cpu_price=0, gpu_price=0,
                         ram_gb=32, cpu_loss=0, parts={'cpu': {}, 'gpu': {}})
        arguments.update(overrides)
        return gaming_objective(**arguments)

    def test_meeting_game_target_beats_matching_generic_gpu_index(self):
        # A game's performance order need not match the all-game GPU index.
        self.assertGreater(self.score(gpu_perf=140), self.score(fps_ratio=.8, low1_ratio=.8))

    def test_frame_time_stability_beats_generic_index_when_average_ties(self):
        self.assertGreater(self.score(gpu_perf=140), self.score(low1_ratio=.6))

    def test_more_fps_never_lowers_game_score(self):
        scores = [self.score(fps_ratio=value, low1_ratio=value) for value in (.4, .8, 1, 2)]
        self.assertEqual(sorted(scores), scores)
        self.assertEqual(scores[-2], scores[-1], 'FPS above the target has diminishing utility')

    def test_capped_games_retain_hardware_tier_and_budget_preferences(self):
        self.assertGreater(self.score(), self.score(gpu_perf=60))
        self.assertGreater(target_price_fit(1500000, 1500000, 2000000, 'mid'), target_price_fit(1600000, 1500000, 2000000, 'mid'))

    def test_margin_counts_until_it_covers_the_likely_error(self):
        self.assertGreater(target_fit(1.2, .1), target_fit(1.0, .1) + .1)
        self.assertAlmostEqual(target_fit(1.6, .1), target_fit(3, .1), places=3)
        self.assertGreater(target_fit(1.0, 0), target_fit(1.0, .3))

    def test_reaching_the_target_is_worth_a_few_percent_over_the_budget(self):
        def rate(ratio, total):
            return (self.score(fps_ratio=ratio, low1_ratio=ratio, uncertainty=.1, low1_uncertainty=.1)
                    + target_price_fit(total, 3000000, 3000000, 'high'))
        self.assertGreater(rate(1.05, 3150000), rate(.92, 2990000))
        self.assertGreater(rate(1.3, 2990000), rate(1.5, 3500000), 'What the target does not need is not worth it')

    def test_price_beyond_the_budget_costs_more_with_every_percent(self):
        cost = [target_price_fit(2000000 * share, 2000000, 2000000, 'high') for share in (1, 1.05, 1.1, 1.15)]
        steps = [before - after for before, after in zip(cost, cost[1:])]
        self.assertEqual(sorted(steps), steps)
        self.assertGreater(steps[0], 0)

    def test_higher_tiers_never_start_with_a_smaller_drive(self):
        storage = [{'id': str(size), 'capacity': size} for size in (256, 512, 1000, 2000)]
        request = RecommendationRequest.from_payload({'resolution': '1440', 'refresh': 144})
        pools = {tier: tier_component_pools(request, tier, {'storage': storage})['storage'] for tier in ('low', 'mid', 'high')}
        self.assertEqual([512, 1000, 1000], [min(p['capacity'] for p in pools[tier]) for tier in ('low', 'mid', 'high')])
        only_small = tier_component_pools(request, 'high', {'storage': storage[:1]})['storage']
        self.assertEqual(storage[:1], only_small, 'A small drive is better than no build')


class AllGameRecommendationTests(unittest.TestCase):
    """Every game has valid FPS and compatible, ordered recommendations."""

    def test_every_game_at_fhd(self):
        self.check_every_game('1080')

    def test_every_game_at_qhd(self):
        self.check_every_game('1440')

    def test_every_game_at_4k(self):
        self.check_every_game('2160')

    def check_every_game(self, resolution):
        identifiers = {
            'gpu': {'gpu_rtx4060', 'gpu_rtx5070', 'gpu_rtx5080', 'gpu_rx9070xt'},
            'cpu': {'cpu_r5_7600', 'cpu_r7_7800x3d', 'cpu_r7_9800x3d'},
            'ram': {'ram_32_ddr5'}, 'mb': {'mb_b650'},
            'psu': {'psu_850'}, 'storage': {'ssd_1tb_gen3', 'ssd_2tb_gen4'},
        }
        inventory = {kind: [row for row in CATALOGS[kind] if row['id'] in ids]
                     for kind, ids in identifiers.items()}
        with patch.object(database, 'db_lookup_price', return_value=None), \
             patch.object(database, 'db_lookup_price_info', return_value=None), \
             patch.object(fps_model, 'db_lookup_benchmarks', return_value=[]):
            for game in GAME_OPTIONS:
                with self.subTest(game=game['id'], resolution=resolution):
                    query = dict(game=game['id'], resolution=resolution, refresh=144,
                                 budget_mode='unlimited')
                    shared = {}
                    candidates = {tier: build_tier_candidates(query, tier, inventory=inventory, shared_fps=shared)
                        for tier in ('low', 'mid', 'high')}
                    selected = select_ordered_tier_plans(candidates)
                    plans = [plan for plan in selected.values() if plan]
                    self.assertTrue(plans)
                    for previous, current in zip(plans, plans[1:]):
                        self.assertGreater(tier_upgrade_quality(previous, current), 0)
                    for plan in plans:
                        self.check_plan(plan, games.game_frame_cap(game['id']))

    def check_plan(self, plan, frame_cap):
        self.assertTrue(plan['compatibility']['compatible'])
        self.assertGreaterEqual(plan['parts']['psu']['watt'], plan['debug']['recommended_psu_watt'])
        for preset, average in plan['fps']['fps_by_option'].items():
            self.assertTrue(math.isfinite(average) and average > 0)
            if frame_cap:
                self.assertLessEqual(average, frame_cap)
            low = plan['fps']['low1_by_option'][preset]
            if low is None:
                self.assertEqual('unavailable', plan['fps']['option_evidence'][preset]['low1_method'])
            else:
                self.assertTrue(0 < low <= average)


if __name__ == '__main__':
    unittest.main()
