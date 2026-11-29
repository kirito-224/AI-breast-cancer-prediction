"""SQLite connection, transaction, and non-destructive schema helpers."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Mapping, Sequence

DATABASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = DATABASE_DIR.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "users.db"
SCHEMA_PATH = DATABASE_DIR / "schema.sql"


def resolve_db_path(db_path: str | Path | None = None) -> Path:
    path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Open one connection with row mappings and FK/busy-timeout settings enabled."""
    connection = sqlite3.connect(resolve_db_path(db_path), timeout=15.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 15000")
    return connection


@contextmanager
def connection(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open a read-oriented connection and always close it."""
    conn = connect(db_path)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open an atomic write transaction; roll back on every exception."""
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def execute_query(
    conn: sqlite3.Connection,
    sql: str,
    parameters: Sequence | Mapping = (),
) -> sqlite3.Cursor:
    """Execute SQL with a separate parameter collection; callers must not interpolate values."""
    return conn.execute(sql, parameters)


def init_db(db_path: str | Path | None = None) -> Path:
    """Create missing tables/indexes and apply safe additive migrations only."""
    path = resolve_db_path(db_path)
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = connect(path)
    try:
        conn.executescript("BEGIN IMMEDIATE;\n" + schema)

        # Additive migration for databases created by an earlier Phase 3 draft.
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(predictions)")}
        if columns and "recipient_email" not in columns:
            conn.execute("ALTER TABLE predictions ADD COLUMN recipient_email TEXT")

        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
    return path
