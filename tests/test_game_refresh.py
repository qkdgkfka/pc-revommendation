import importlib.util
import json
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("refresh_games",ROOT/"scripts/refresh_game_data.py")
refresh=importlib.util.module_from_spec(spec);spec.loader.exec_module(refresh)

class GameRefreshTests(unittest.TestCase):
    def test_merge_preserves_other_sources_and_pending(self):
        snapshot={"measurements":[{"source_url":"a"},{"source_url":"b"}],"pending_measurements":[{"source_url":"b"}]}
        refresh.replace_source(snapshot,"a",[{"source_url":"a","avg_fps":42}],[],{"url":"a"})
        self.assertEqual(len(snapshot["measurements"]),2)
        self.assertEqual(snapshot["pending_measurements"],[{"source_url":"b"}])
        self.assertEqual(snapshot["sources"],[{"url":"a"}])

    def test_invalid_numeric_cells_are_never_guessed(self):
        for value in ("13 7","-","NaN","inf","120fps","0","1501"):
            self.assertIsNone(refresh.number(value))
        self.assertEqual(refresh.number("58.5"),58.5)
        self.assertNotIn("rx7080xt",refresh.GPU_MAP)

    def test_csv_requires_reference_cpu_and_native_methodology(self):
        html='<h1>Review</h1><script type="application/ld+json">{"@type":"Article","datePublished":"2025-03-05"}</script>'
        with self.assertRaises(ValueError):refresh.parse_b2g(html,"invalid csv")

    def test_saved_rows_validate_and_pending_are_excluded(self):
        from pcbuilder.performance.measurements import load_measurements
        loaded=load_measurements()
        snapshot=json.loads((ROOT/"data/game_benchmarks.json").read_text(encoding="utf8"))
        self.assertEqual(len(loaded),len(snapshot["measurements"]))
        self.assertGreater(len(snapshot["pending_measurements"]),0)
        for row in loaded:
            self.assertIs(row["ray_tracing"],False)
            self.assertEqual(row["upscaling"],"native")
            self.assertIs(row["frame_generation"],False)
        for game in ["csgo2","pubg","baldurs_gate3","zenless_zone_zero"]:
            self.assertTrue(any(r["game"]==game for r in loaded),game)

    def test_cap_remains_game_rule_not_fabricated_measurement(self):
        from pcbuilder.performance.games import game_frame_cap
        self.assertEqual(game_frame_cap("genshin_impact"),60)
        self.assertEqual(game_frame_cap("elden_ring"),60)
        self.assertEqual(game_frame_cap("honkai_star_rail"),60)
        self.assertEqual(game_frame_cap("neverness_to_everness"),120)
        self.assertIsNone(game_frame_cap("zenless_zone_zero"))

    def test_locked_games_never_show_or_target_more_than_their_limit(self):
        from pcbuilder.performance import fps, games
        from pcbuilder.catalogs.game_catalog import GAME_OPTIONS
        from pcbuilder.catalogs.part_catalog import CATALOGS
        self.assertLessEqual(set(games._FRAME_CAPS),{game["id"] for game in GAME_OPTIONS})
        fast=[next(row for row in CATALOGS[kind] if row["id"]==part) for kind,part in (("gpu","gpu_rtx5090"),("cpu","cpu_r7_9800x3d"))]
        ram={"gb":32,"type":"DDR5","speed":6000}
        for game,cap in games._FRAME_CAPS.items():
            result=fps.estimate_fps_bundle(*fast,ram,game,"1080",360,[])
            self.assertEqual(result["target_fps"],min(360,cap),game)
            self.assertLessEqual(max(result["fps_by_option"].values()),cap,game)
        self.assertEqual(games.target_fps_for_game(60,"wuthering_waves"),60)

if __name__=="__main__":unittest.main()
