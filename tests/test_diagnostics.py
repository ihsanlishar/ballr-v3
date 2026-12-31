"""Known outcomes, bounded audit retention, and compatible snapshot backups."""
import _test_environment
import json
import math
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from diagnostics import evaluate
from database import connect, initialize
from performance import save_snapshot, ensure_schema
from recover_storage import export_football_data


def forecast(identifier=1, probs=(.6, .2, .2), score=(2, 1), kickoff='2026-10-01T12:00:00Z'):
    return [identifier, 'premier_league', 'Home', 'Away', kickoff,
            '2026-09-30T14:00:00Z', 'elo-mc-v1', *probs, .5, .25, .25,
            'FINISHED', *score, kickoff, 'Home', 'Away', None]


class DiagnosticsTests(unittest.TestCase):
    def test_known_metrics_baselines_and_outcome_confusion(self):
        rows = [forecast(), forecast(2, (.2,.5,.3), (1,1)), forecast(3, (.7,.2,.1), (0,2))]
        data = evaluate(iter(rows), 'premier_league', 'elo-mc-v1')
        self.assertEqual(data['evaluated'], 3)
        self.assertAlmostEqual(data['accuracy'], 2/3)
        self.assertAlmostEqual(data['brier'], (.24+.38+1.34)/3)
        self.assertAlmostEqual(data['log_loss'], -(math.log(.6)+math.log(.5)+math.log(.1))/3)
        self.assertAlmostEqual(data['home_baseline_accuracy'], 1/3)
        self.assertAlmostEqual(data['baseline_accuracy'], 1/3)
        self.assertEqual(data['confusion'], [[1,0,0],[0,1,0],[1,0,0]])
        self.assertEqual(data['outcomes'][1]['recall'], 1)
        self.assertEqual(data['outcomes'][2]['recall'], 0)
        self.assertEqual(sum(v['count'] for v in data['confidence']), 3)
        self.assertEqual(sum(v['count'] for v in data['calibration']), 9)
        self.assertEqual(data['monthly'][0]['correct'], 2)
        self.assertEqual(data['recent_misses'][0]['match_id'], 3)
        self.assertIsNone(data['recent_matches'][0]['snapshot'])

    def test_empty_pending_changed_fixture_and_zero_probabilities(self):
        self.assertIsNone(evaluate([], 'x','v')['accuracy'])
        pending = forecast(1); pending[13] = 'TIMED'; pending[14] = None
        changed = forecast(2); changed[16] = '2026-10-02T12:00:00Z'
        data = evaluate([pending, changed, forecast(3, (0,0,1))], 'x','v')
        self.assertEqual((data['pending'], data['excluded'], data['evaluated']), (1,1,1))
        self.assertTrue(math.isfinite(data['log_loss']))
        self.assertEqual(data['confidence'][0]['range'], '90–100%')

    def test_confident_accuracy_uses_inclusive_threshold_and_evaluated_matches(self):
        low_confidence = forecast(1, (.499, .301, .2))
        exactly_half = forecast(2, (.5, .3, .2))
        missed = forecast(3, (.7, .2, .1), (0, 1))
        changed = forecast(4)
        changed[16] = '2026-10-02T12:00:00Z'
        pending = forecast(5)
        pending[13] = 'TIMED'
        data = evaluate([low_confidence, exactly_half, missed, changed, pending], 'x', 'v')
        self.assertEqual(data['evaluated'], 3)
        self.assertEqual(data['confidence_at_least_50'], {'count': 2, 'accuracy': .5})
        data = evaluate([low_confidence], 'x', 'v')
        self.assertEqual(data['confidence_at_least_50'], {'count': 0, 'accuracy': None})

    def test_audit_is_bounded_and_keeps_latest_misses(self):
        data = evaluate((forecast(i, (.1,.1,.8)) for i in range(1000)), 'x','v')
        self.assertEqual(data['evaluated'], 1000)
        self.assertEqual(len(data['recent_matches']), 50)
        self.assertEqual(len(data['recent_misses']), 50)
        self.assertEqual(data['recent_misses'][0]['match_id'], 999)

    def test_months_and_exact_tie_scoring(self):
        data = evaluate([forecast(1, (.4,.4,.2)), forecast(2, kickoff='2026-11-01T12:00:00Z')], 'x','v')
        self.assertEqual([v['month'] for v in data['monthly']], ['2026-10','2026-11'])
        self.assertEqual(data['accuracy'], 1)

    def test_snapshot_retention_immutability_and_backup_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            source = str(Path(folder)/'source.db'); output = str(Path(folder)/'backup.db')
            initialize(source)
            ensure_schema(source)  # Migration is idempotent.
            with closing(connect(source)) as conn, conn:
                for i in range(3):
                    row = forecast(i)
                    row[5] = f'2026-09-{28+i}T14:00:00Z'
                    conn.execute('INSERT INTO prediction_archive VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)', row[:13])
                    with patch('performance.SNAPSHOT_LIMIT', 2):
                        save_snapshot(conn, i, {'home_rating': 1500}, ({}, {}, 'revision'), {'stale':False})
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM prediction_snapshots').fetchone()[0], 2)
                self.assertIsNone(conn.execute('SELECT * FROM prediction_snapshots WHERE match_id=0').fetchone())
                save_snapshot(conn, 2, {'home_rating': 1900}, ({}, {}, 'different'), {})
                encoded = conn.execute('SELECT payload FROM prediction_snapshots WHERE match_id=2').fetchone()[0]
                self.assertEqual(json.loads(encoded)['home_rating'], 1500)
                self.assertLessEqual(len(encoded.encode()), 2048)
            counts = export_football_data(source, output)
            self.assertEqual(counts['prediction_snapshots'], 2)
            with closing(connect(output)) as conn:
                self.assertEqual(conn.execute('SELECT payload FROM prediction_snapshots WHERE match_id=2').fetchone()[0], encoded)
            # Pre-upgrade databases export successfully and gain the new empty table.
            with closing(connect(source)) as conn, conn:
                conn.execute('DROP TABLE prediction_snapshots')
            legacy = str(Path(folder)/'legacy.db')
            export_football_data(source, legacy)
            with closing(connect(legacy)) as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM prediction_snapshots').fetchone()[0], 0)
