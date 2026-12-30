# This file opens SQLite connections and sets up Ballr's database at startup.
# Callers can supply a file path or use the one from the app configuration.
# SQLite waits up to 10 seconds for a lock before reporting an error.
# We enable write-ahead logging so readers can keep working during updates.
# Each module creates its own tables for matches, prices or saved forecasts.
# Callers get a connection that they are responsible for closing.
"""Consistent SQLite connections; callers close connections explicitly."""
import sqlite3
from pathlib import Path
from config import DB_PATH


def connect(db_path=DB_PATH):
    return sqlite3.connect(db_path, timeout=10)


def initialize(db_path=DB_PATH):
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    try:
        conn.execute('PRAGMA journal_mode=WAL')
    finally:
        conn.close()
    from ingest_last_season import ensure_schema
    from markets.polymarket_client import ensure_price_schema
    ensure_schema(db_path)
    ensure_price_schema(db_path)
    from performance import ensure_schema as ensure_archive_schema
    ensure_archive_schema(db_path)
