"""Behavioral model contracts, without provider calls or user databases."""
import _test_environment  # Must precede application imports.
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from models.elo_engine import update_ratings
from models.match_simulator import (simulate_match, score_projection,
                             dixon_coles_correction, MAX_MODEL_GOALS)


class ModelContractTests(unittest.TestCase):
    def test_simulation_is_seeded_finite_and_normalized_with_rounding(self):
        for home, away in ((1500,1500), (1900,1200), (1200,1900)):
            first = simulate_match(home,away,n_simulations=5000,seed=42)
            self.assertEqual(first,simulate_match(home,away,n_simulations=5000,seed=42))
            self.assertTrue(all(math.isfinite(p) and 0 <= p <= 100 for p in first))
            self.assertAlmostEqual(sum(first),100,delta=.151)

    def test_elo_conserves_total_strength_and_rewards_unexpected_win(self):
        home, away = update_ratings(1400,1700,2,0)
        self.assertAlmostEqual(home+away,3100)
        self.assertGreater(home,1400)
        self.assertLess(away,1700)

    def test_score_grid_finite_mass_and_projection_bounds(self):
        stats = dict(home_goals_per_game=1.5,away_goals_per_game=1.2,
                     home_conceded_per_game=1.2,away_conceded_per_game=1.5,
                     clean_sheet_rate=.2,win_rate=1/3,gd_per_game=0,form_string='WDL')
        profiles = dict(teams={},default_stats=stats,league_home_goals=1.5,league_away_goals=1.2)
        output = score_projection(1500,1500,profiles,'A','B',max_goals=MAX_MODEL_GOALS)
        values = [p for row in output['score_matrix'] for p in row]
        self.assertEqual(len(values),81)
        self.assertTrue(all(math.isfinite(p) and 0 <= p <= 100 for p in values))
        self.assertAlmostEqual(sum(values),100,delta=81*.005+.001)
        for key in ('home_xg','away_xg'):
            self.assertTrue(.3 <= output[key] <= 4)
        self.assertEqual(len(output['top_scorelines']),3)

    def test_default_dixon_coles_is_neutral(self):
        for home in range(3):
            for away in range(3):
                self.assertEqual(dixon_coles_correction(home,away,1.7,1.1),1)

    def test_backtest_predicts_target_before_applying_its_result(self):
        from analysis import backtest
        matches = [('A','B',1,0,'2026-01-01T12:00:00Z'),
                   ('A','B',0,4,'2026-01-08T12:00:00Z')]
        observed = []
        def simulate(h,a,**kwargs):
            observed.append((h,a))
            return 40,30,30
        with patch.object(backtest,'get_chronological_matches',return_value=matches), \
             patch.object(backtest,'simulate_match',side_effect=simulate):
            results = backtest.run_backtest('test',warmup_matches=1)
        self.assertEqual(observed,[update_ratings(1500,1500,1,0)])
        self.assertEqual(results[0]['actual'],'AWAY')

    def test_discovery_import_order_cannot_select_a_user_database(self):
        # Reproduce the former failure order in a fresh interpreter.
        with tempfile.TemporaryDirectory() as folder:
            sentinel = Path(folder)/'user.db'
            sentinel.write_bytes(b'USER DATA MUST NOT BE TOUCHED')
            script = """
import sys
sys.path.insert(0, 'tests')
import test_memory_usage
import test_diagnostics
import test_regressions
import config, database, api, _test_environment
from pathlib import Path
expected = str(Path(_test_environment.SANDBOX.name)/'test.db')
assert config.DB_PATH == expected
assert database.connect.__defaults__[0] == expected
assert api.DB_PATH == expected
database.initialize()
"""
            result = subprocess.run([sys.executable,'-c',script],
                env=dict(os.environ,BALLR_DB_PATH=str(sentinel)),capture_output=True,text=True,timeout=15)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(sentinel.read_bytes(),b'USER DATA MUST NOT BE TOUCHED')
