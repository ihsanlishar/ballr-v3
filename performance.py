# This file saves predictions before kickoff so we can check them against results.
# Every five minutes, it looks in SQLite for matches starting in the next 24 hours.
# It asks the prediction code for each new forecast and scales the three outcome
# probabilities to add up to 1, accounting for rounding.
# Each match ID gets one archive entry so later updates can't replace the pick.
# When a Beta forecast is available, both forecasts are saved in one transaction.
# For performance reports, we pair the saved picks with results from SQLite
# and pass them to diagnostics for scoring.
"""Immutable pre-kickoff forecasts and honest, forward-looking evaluation."""
import beta
import json
import logging
import threading
import time
from contextlib import closing
from datetime import datetime, timezone, timedelta
from config import DB_PATH
from database import connect
from leagues import LEAGUES
from operations import report
from readiness import league_status
from storage_guard import allow_optional_writes

logger = logging.getLogger(__name__)
ARCHIVE_LIMIT = 100000
SNAPSHOT_LIMIT = 5000
SNAPSHOT_BYTES = 2048


def ensure_schema(db_path=DB_PATH):
    with closing(connect(db_path)) as conn, conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS prediction_archive (
            match_id INTEGER PRIMARY KEY, competition TEXT NOT NULL,
            home_team TEXT NOT NULL, away_team TEXT NOT NULL,
            kickoff TEXT NOT NULL, recorded_at TEXT NOT NULL, model_version TEXT NOT NULL,
            home_prob REAL NOT NULL, draw_prob REAL NOT NULL, away_prob REAL NOT NULL,
            baseline_home REAL NOT NULL, baseline_draw REAL NOT NULL, baseline_away REAL NOT NULL
        )''')

        conn.execute('''CREATE TABLE IF NOT EXISTS beta_forecasts (
            match_id INTEGER PRIMARY KEY, version TEXT NOT NULL,
            home_prob REAL NOT NULL, draw_prob REAL NOT NULL, away_prob REAL NOT NULL
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS prediction_snapshots (
            match_id INTEGER PRIMARY KEY, payload TEXT NOT NULL CHECK(length(payload) <= 2048)
        )''')


def save_snapshot(conn, match_id, prediction, context, freshness):
    # Fixed scalar whitelist: never retain raw provider payloads or score grids.
    keys = ('home_rating', 'away_rating', 'home_rating_known', 'away_rating_known',
            'home_form', 'away_form', 'home_xg', 'away_xg')
    payload = {key: prediction.get(key) for key in keys}
    for side in ('home', 'away'):
        payload[f'{side}_rating'] = context[0].get(
            prediction.get(f'{side}_team'), payload[f'{side}_rating'])
    payload.update(schema_version=1, results_revision=context[2],
                   last_results_sync=freshness.get('last_results_sync'),
                   results_stale=freshness.get('stale'),
                   input_note='For elo-mc-v1, Elo ratings drive the outcome probabilities. Form and projected goals are diagnostic context, not additional inputs to that model.')
    encoded = json.dumps(payload, separators=(',', ':'))
    if len(encoded.encode('utf-8')) > SNAPSHOT_BYTES:
        return
    conn.execute('INSERT OR IGNORE INTO prediction_snapshots VALUES (?, ?)', (match_id, encoded))
    conn.execute('''DELETE FROM prediction_snapshots WHERE match_id IN (
        SELECT s.match_id FROM prediction_snapshots s
        LEFT JOIN prediction_archive p ON p.match_id=s.match_id
        ORDER BY p.recorded_at DESC, s.match_id DESC LIMIT -1 OFFSET ?)
        ''', (SNAPSHOT_LIMIT,))


def capture_predictions(db_path=DB_PATH, now=None):
    from predictions import model_context, cached_prediction, MODEL_VERSION
    now = now or datetime.now(timezone.utc)
    if not allow_optional_writes(db_path):
        report('prediction_archive', 'storage_paused')
        return 0
    captured = 0
    for league in LEAGUES:
        freshness = league_status(league, db_path)
        if not freshness['ready']:
            continue
        with closing(connect(db_path)) as conn:
            fixtures = conn.execute("""SELECT id, home_team, away_team, utc_date FROM matches
                WHERE competition=? AND status IN ('SCHEDULED', 'TIMED')
                AND id NOT IN (SELECT match_id FROM prediction_archive)""", (league,)).fetchall()
        upcoming = []
        for row in fixtures:
            if not row[1] or not row[2]:
                continue
            try:
                kickoff = datetime.fromisoformat(row[3].replace('Z', '+00:00'))
                if kickoff.tzinfo is None:
                    continue
            except (ValueError, AttributeError):
                continue
            if now < kickoff <= now + timedelta(hours=24):
                upcoming.append(row)
        if not upcoming:
            continue
        context = model_context(league, db_path)
        for match_id, home, away, kickoff in upcoming:
            if not allow_optional_writes(db_path):
                report('prediction_archive', 'storage_paused')
                return captured
            fixture = {'home_team': home, 'away_team': away, 'utc_date': kickoff}
            prediction = cached_prediction(league, fixture, context, db_path)
            # Recheck wall time after computation: never archive after kickoff.
            recorded = max(now, datetime.now(timezone.utc))
            if recorded >= datetime.fromisoformat(kickoff.replace('Z', '+00:00')):
                continue
            probs = [prediction[key] for key in ('home_pct', 'draw_pct', 'away_pct')]
            total = sum(probs)
            with closing(connect(db_path)) as conn, conn:
                conn.execute('BEGIN IMMEDIATE')
                if conn.execute('SELECT COUNT(*) FROM prediction_archive').fetchone()[0] >= ARCHIVE_LIMIT:
                    report('prediction_archive', 'capacity')
                    return captured
                challenger = None
                if MODEL_VERSION == 'elo-mc-v1':
                    try:
                        challenger = beta.probabilities(conn, match_id, league, home, away, kickoff,
                                                        [p / total for p in probs], recorded)
                    except (ValueError, TypeError, ArithmeticError):
                        logger.exception('Skipping invalid beta inputs for %s', match_id)
                recorded = max(now, datetime.now(timezone.utc))
                if recorded >= datetime.fromisoformat(kickoff.replace('Z', '+00:00')):
                    continue
                cursor = conn.execute('''INSERT OR IGNORE INTO prediction_archive
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                    (match_id, league, home, away, kickoff, recorded.isoformat(), MODEL_VERSION,
                     *(p / total for p in probs), *context[3]))
                if cursor.rowcount:
                    if challenger is not None:
                        conn.execute('INSERT INTO beta_forecasts VALUES (?, ?, ?, ?, ?)',
                                     (match_id, beta.VERSION, *challenger))
                    save_snapshot(conn, match_id, prediction, context, freshness)
                captured += cursor.rowcount
    report('prediction_archive')
    return captured


def performance_report(league, db_path=DB_PATH):
    from predictions import MODEL_VERSION
    from diagnostics import evaluate
    with closing(connect(db_path)) as conn:
        rows = conn.execute('''SELECT p.*, m.status, m.home_score, m.away_score,
            m.utc_date, m.home_team, m.away_team, s.payload FROM prediction_archive p
            LEFT JOIN matches m ON p.match_id=m.id
            LEFT JOIN prediction_snapshots s ON p.match_id=s.match_id
            WHERE p.competition=? AND p.model_version=?
            ORDER BY p.kickoff, p.match_id''', (league, MODEL_VERSION))
        return evaluate(rows, league, MODEL_VERSION)


def _capture_loop(db_path):
    while True:
        try:
            capture_predictions(db_path)
        except Exception:
            report('prediction_archive', 'error')
            logger.exception('Prediction recording failed; will retry')
        time.sleep(300)


def start_prediction_archive(db_path=DB_PATH):
    thread = threading.Thread(target=_capture_loop, args=(db_path,), daemon=True,
                              name='prediction-archive')
    thread.start()
    return thread
