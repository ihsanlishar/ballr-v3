import _test_environment
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import api
import beta
import database
import performance
from recover_storage import export_football_data


class BetaTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = str(Path(folder.name)/'source.db')
        database.initialize(self.db)
        self.now = datetime.now(timezone.utc)
        self.kick = (self.now + timedelta(hours=4)).isoformat()
        with closing(database.connect(self.db)) as c, c:
            c.execute("INSERT INTO matches VALUES(1,'premier_league',2025,'2025-01-01','H','A',2,0,'FINISHED')")
            c.execute("INSERT INTO matches VALUES(2,'premier_league',2026,?,'H','A',NULL,NULL,'TIMED')",(self.kick,))

    def capture(self):
        ctx = ({}, {}, 'abc', (.4,.3,.3))
        with patch('performance.league_status',return_value={'ready':True}), \
             patch('performance.allow_optional_writes',return_value=True), \
             patch('predictions.model_context',return_value=ctx), \
             patch('predictions.cached_prediction',return_value=dict(home_pct=48,draw_pct=26,away_pct=26)):
            return performance.capture_predictions(self.db)

    def test_pair_and_backup(self):
        self.assertEqual(self.capture(),1)
        before = beta.report(self.db)
        self.assertEqual(before['n'],0)
        self.assertEqual(len(before['upcoming']),1)
        p,q = before['upcoming'][0]['probs']
        self.assertEqual(p,(.48,.26,.26))
        self.assertNotEqual(p,q)
        self.assertAlmostEqual(sum(q),1)
        self.assertEqual(self.capture(),0)
        self.assertEqual(beta.report(self.db),before)
        dest = self.db+'.backup'
        self.assertEqual(export_football_data(self.db,dest)['beta_forecasts'],1)
        self.assertEqual(beta.report(dest),before)
        with patch.object(api,'DB_PATH',self.db):
            client = api.app.test_client()
            self.assertEqual(client.get('/api/beta?league=no').status_code,400)
            self.assertEqual(client.get('/api/beta?league=la_liga').json['upcoming'],[])
            self.assertEqual(client.get('/api/beta').json['upcoming'][0]['locked'],before['upcoming'][0]['locked'])

    def test_finished_reschedule_and_old_forecasts(self):
        self.capture()
        with closing(database.connect(self.db)) as c, c:
            c.execute("UPDATE matches SET status='FINISHED',home_score=2,away_score=1 WHERE id=2")
        with patch('beta.datetime',wraps=datetime) as clock:
            clock.now.return_value = self.now+timedelta(days=1)
            scored = beta.report(self.db)
            self.assertEqual(scored['counts']['both'],1)
            self.assertEqual(scored['trend'][0]['v2'],1)
            self.assertEqual(scored['results'][0]['score'],[2,1])
            with closing(database.connect(self.db)) as c, c:
                c.execute("UPDATE matches SET utc_date='2030-01-01T00:00:00Z' WHERE id=2")
            self.assertEqual(beta.report(self.db)['n'],0)
        with closing(database.connect(self.db)) as c, c:
            c.execute('DELETE FROM beta_forecasts')
            c.execute("UPDATE matches SET status='TIMED',utc_date=? WHERE id=2",(self.kick,))
        self.assertEqual(self.capture(),0)
        self.assertEqual(beta.report(self.db)['upcoming'],[])

    def test_no_late_or_retroactive_pair(self):
        with closing(database.connect(self.db)) as c, c:
            c.execute('UPDATE matches SET utc_date=? WHERE id=2',(self.now.isoformat(),))
        self.assertEqual(self.capture(),0)
        self.assertEqual(beta.report(self.db)['n'],0)
