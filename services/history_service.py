"""User-scoped prediction history, filters, pagination, and SQL analytics."""

from __future__ import annotations

from datetime import date
from math import ceil

from database.db import connection, execute_query
from repositories import prediction_repository as repository

MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 20
MAX_RECENT_ITEMS = 100


def _as_iso_date(value: str | date | None, field_name: str) -> str | None:
    if value is None or value == "":
        return None
    try:
        return date.fromisoformat(value).isoformat() if isinstance(value, str) else value.isoformat()
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be an ISO date (YYYY-MM-DD).") from exc


def _validate_date_range(date_from: str | date | None, date_to: str | date | None):
    start = _as_iso_date(date_from, "date_from")
    end = _as_iso_date(date_to, "date_to")
    if start and end and start > end:
        raise ValueError("date_from must not be later than date_to.")
    return start, end


def _validate_page(page: int, page_size: int):
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise ValueError("page must be a positive integer.")
    if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= MAX_PAGE_SIZE:
        raise ValueError(f"page_size must be between 1 and {MAX_PAGE_SIZE}.")


def _validate_user_id(user_id: int):
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise ValueError("A valid authenticated user ID is required.")


def get_user_prediction_history(user_id: int, limit: int = DEFAULT_PAGE_SIZE, offset: int = 0, db_path=None) -> list[dict]:
    _validate_user_id(user_id)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_PAGE_SIZE:
        raise ValueError(f"limit must be between 1 and {MAX_PAGE_SIZE}.")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("offset must be a non-negative integer.")
    return repository.get_predictions_by_user(user_id, limit=limit, offset=offset, db_path=db_path)


def get_prediction_details(user_id: int, prediction_id: int, db_path=None) -> dict | None:
    _validate_user_id(user_id)
    record = repository.get_prediction_by_id(prediction_id, user_id, db_path=db_path)
    if record is None:
        return None
    features = repository.get_prediction_features(prediction_id, user_id, db_path=db_path)
    if features is None:
        return None
    # Recipient addresses are needed only by the mail-delivery route. Keep them
    # out of general history/detail responses and generated report data.
    record.pop("recipient_email", None)
    return {**record, "features": features}


def filter_predictions_by_diagnosis(
    user_id: int, diagnosis: str, limit: int = DEFAULT_PAGE_SIZE, offset: int = 0, db_path=None
) -> list[dict]:
    if diagnosis not in {"B", "M"}:
        raise ValueError("diagnosis must be B or M.")
    _validate_user_id(user_id)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_PAGE_SIZE:
        raise ValueError(f"limit must be between 1 and {MAX_PAGE_SIZE}.")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("offset must be a non-negative integer.")
    return repository.get_predictions_by_user(
        user_id, limit=limit, offset=offset, diagnosis=diagnosis, db_path=db_path
    )


def filter_predictions_by_date(
    user_id: int,
    date_from: str | date | None = None,
    date_to: str | date | None = None,
    limit: int = DEFAULT_PAGE_SIZE,
    offset: int = 0,
    db_path=None,
) -> list[dict]:
    _validate_user_id(user_id)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_PAGE_SIZE:
        raise ValueError(f"limit must be between 1 and {MAX_PAGE_SIZE}.")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("offset must be a non-negative integer.")
    start, end = _validate_date_range(date_from, date_to)
    return repository.get_predictions_by_user(
        user_id, limit=limit, offset=offset, date_from=start, date_to=end, db_path=db_path
    )


def get_paginated_history(
    user_id: int,
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
    diagnosis: str | None = None,
    date_from: str | date | None = None,
    date_to: str | date | None = None,
    db_path=None,
) -> dict:
    _validate_user_id(user_id)
    _validate_page(page, page_size)
    if diagnosis is not None and diagnosis not in {"B", "M"}:
        raise ValueError("diagnosis must be B or M.")
    start, end = _validate_date_range(date_from, date_to)

    clauses = ["user_id = ?"]
    params = [user_id]
    if diagnosis:
        clauses.append("diagnosis = ?")
        params.append(diagnosis)
    if start:
        clauses.append("DATE(created_at) >= DATE(?)")
        params.append(start)
    if end:
        clauses.append("DATE(created_at) <= DATE(?)")
        params.append(end)
    where = " AND ".join(clauses)
    with connection(db_path) as conn:
        total = execute_query(
            conn, "SELECT COUNT(*) FROM predictions WHERE " + where, params
        ).fetchone()[0]
    items = repository.get_predictions_by_user(
        user_id,
        limit=page_size,
        offset=(page - 1) * page_size,
        diagnosis=diagnosis,
        date_from=start,
        date_to=end,
        db_path=db_path,
    )
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": int(total),
        "pages": ceil(total / page_size) if total else 0,
    }


def get_prediction_counts_by_date_range(
    user_id: int, date_from: str | date, date_to: str | date, db_path=None
) -> list[dict]:
    _validate_user_id(user_id)
    start, end = _validate_date_range(date_from, date_to)
    if not start or not end:
        raise ValueError("Both date_from and date_to are required.")
    with connection(db_path) as conn:
        rows = execute_query(
            conn,
            """SELECT DATE(created_at) AS day, COUNT(*) AS total
               FROM predictions
               WHERE user_id = ? AND DATE(created_at) >= DATE(?) AND DATE(created_at) <= DATE(?)
               GROUP BY DATE(created_at) ORDER BY day""",
            (user_id, start, end),
        ).fetchall()
    return [dict(row) for row in rows]


def get_prediction_analytics(
    user_id: int,
    date_from: str | date | None = None,
    date_to: str | date | None = None,
    recent_limit: int = 10,
    db_path=None,
) -> dict:
    """Return per-user aggregates using SQL COUNT/AVG/GROUP BY, not Python row scans."""
    _validate_user_id(user_id)
    start, end = _validate_date_range(date_from, date_to)
    if isinstance(recent_limit, bool) or not isinstance(recent_limit, int) or not 1 <= recent_limit <= MAX_RECENT_ITEMS:
        raise ValueError(f"recent_limit must be between 1 and {MAX_RECENT_ITEMS}.")

    clauses = ["user_id = ?"]
    params = [user_id]
    if start:
        clauses.append("DATE(created_at) >= DATE(?)")
        params.append(start)
    if end:
        clauses.append("DATE(created_at) <= DATE(?)")
        params.append(end)
    where = " AND ".join(clauses)

    with connection(db_path) as conn:
        summary = execute_query(
            conn,
            """SELECT COUNT(*) AS total,
                      SUM(CASE WHEN diagnosis = 'B' THEN 1 ELSE 0 END) AS benign,
                      SUM(CASE WHEN diagnosis = 'M' THEN 1 ELSE 0 END) AS malignant,
                      AVG(confidence) AS average_confidence
               FROM predictions WHERE """ + where,
            params,
        ).fetchone()
        daily = execute_query(
            conn,
            """SELECT DATE(created_at) AS period, COUNT(*) AS total
               FROM predictions WHERE """ + where +
            " GROUP BY DATE(created_at) ORDER BY period",
            params,
        ).fetchall()
        monthly = execute_query(
            conn,
            """SELECT STRFTIME('%Y-%m', created_at) AS period, COUNT(*) AS total
               FROM predictions WHERE """ + where +
            " GROUP BY STRFTIME('%Y-%m', created_at) ORDER BY period",
            params,
        ).fetchall()
        recent = execute_query(
            conn,
            """SELECT id, diagnosis, confidence, model_version, created_at
               FROM predictions WHERE """ + where +
            " ORDER BY created_at DESC, id DESC LIMIT ?",
            [*params, recent_limit],
        ).fetchall()

    total = int(summary["total"] or 0)
    benign = int(summary["benign"] or 0)
    malignant = int(summary["malignant"] or 0)
    return {
        "total_count": total,
        "benign_count": benign,
        "malignant_count": malignant,
        "benign_percentage": benign * 100.0 / total if total else 0.0,
        "malignant_percentage": malignant * 100.0 / total if total else 0.0,
        "average_confidence": float(summary["average_confidence"]) if summary["average_confidence"] is not None else None,
        "daily_counts": [dict(row) for row in daily],
        "monthly_counts": [dict(row) for row in monthly],
        "recent_activity": [dict(row) for row in recent],
        "date_range_counts": get_prediction_counts_by_date_range(user_id, start, end, db_path=db_path)
        if start and end else [],
    }
