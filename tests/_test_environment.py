"""Select isolated test storage before importing any application module.

Configuration captures BALLR_DB_PATH at import time. All test modules must import
this helper first, so discovery order cannot redirect tests to a user's database.
"""
import os
from pathlib import Path
import tempfile

SANDBOX = tempfile.TemporaryDirectory(prefix='ballr-tests-')
os.environ['BALLR_DB_PATH'] = str(Path(SANDBOX.name) / 'test.db')
os.environ['FOOTBALL_DATA_API_KEY'] = 'test-only'
os.environ['BALLR_MODEL'] = 'elo-mc-v1'
os.environ.pop('BALLR_MAINTENANCE', None)
