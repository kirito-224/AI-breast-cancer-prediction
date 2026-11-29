"""Small SQLite-backed fixed-window limits shared by app workers."""

from __future__ import annotations

import time

from database.db import connect


class RateLimitExceeded(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = max(1, int(retry_after))
        super().__init__("Rate limit exceeded.")


def consume_user_quota(
    user_id: int,
    limit: int,
    window_seconds: int,
    db_path=None,
    now: int | None = None,
) -> None:
    """Consume one quota unit atomically or raise with a retry delay."""
    if user_id <= 0 or limit <= 0 or window_seconds <= 0:
        raise ValueError("Rate-limit parameters must be positive.")
    current_time = int(time.time()) if now is None else int(now)
    conn = connect(db_path)
    try:
        # Serialize read/modify/write across workers using this SQLite database.
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT window_started_at, request_count FROM api_rate_limits WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row is None or current_time - int(row["window_started_at"]) >= window_seconds:
            conn.execute(
                """INSERT INTO api_rate_limits(user_id, window_started_at, request_count)
                   VALUES (?, ?, 1)
                   ON CONFLICT(user_id) DO UPDATE SET
                     window_started_at = excluded.window_started_at,
                     request_count = 1""",
                (user_id, current_time),
            )
            conn.commit()
            return

        started_at = int(row["window_started_at"])
        count = int(row["request_count"])
        if count >= limit:
            retry_after = started_at + window_seconds - current_time
            conn.rollback()
            raise RateLimitExceeded(retry_after)

        conn.execute(
            "UPDATE api_rate_limits SET request_count = request_count + 1 WHERE user_id = ?",
            (user_id,),
        )
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()
