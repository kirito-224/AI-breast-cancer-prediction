"""Independent SQLite-backed AI quota, shared by all API workers."""

from __future__ import annotations

import time

from database.db import connect
from services.api_rate_limiter import RateLimitExceeded


def consume_ai_quota(user_id: int, limit: int, window_seconds: int, db_path=None, now: int | None = None):
    current = int(time.time()) if now is None else int(now)
    conn = connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT window_started_at, request_count FROM api_ai_rate_limits WHERE user_id = ?", (user_id,)).fetchone()
        if row is None or current - int(row["window_started_at"]) >= window_seconds:
            conn.execute(
                """INSERT INTO api_ai_rate_limits(user_id, window_started_at, request_count) VALUES (?, ?, 1)
                   ON CONFLICT(user_id) DO UPDATE SET window_started_at=excluded.window_started_at, request_count=1""",
                (user_id, current),
            )
            conn.commit()
            return
        started, count = int(row["window_started_at"]), int(row["request_count"])
        if count >= limit:
            conn.rollback()
            raise RateLimitExceeded(started + window_seconds - current)
        conn.execute("UPDATE api_ai_rate_limits SET request_count=request_count+1 WHERE user_id=?", (user_id,))
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()
