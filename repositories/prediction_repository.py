"""Parameterized persistence operations for prediction records."""

from __future__ import annotations

import math
import sqlite3
from typing import Any, Mapping

from database.db import connection, execute_query, transaction
from services.prediction_service import DIAGNOSTIC_FEATURES


class PredictionRepositoryError(ValueError):
    """Raised when a prediction record does not satisfy repository invariants."""


def _validate_prediction(user_id: int, diagnosis: str, confidence: float, features: Mapping[str, Any]):
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise PredictionRepositoryError("A valid authenticated user ID is required.")
    if diagnosis not in {"B", "M"}:
        raise PredictionRepositoryError("Diagnosis must be B or M.")
    try:
        confidence = float(confidence)
    except (TypeError, ValueError, OverflowError) as exc:
        raise PredictionRepositoryError("Confidence must be a finite value from 0 to 1.") from exc
    if not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
        raise PredictionRepositoryError("Confidence must be a finite value from 0 to 1.")
    if not isinstance(features, Mapping) or set(features) != set(DIAGNOSTIC_FEATURES):
        raise PredictionRepositoryError("Exactly 30 named diagnostic features are required.")

    rows = []
    for feature_name in DIAGNOSTIC_FEATURES:
        try:
            feature_value = float(features[feature_name])
        except (TypeError, ValueError, OverflowError) as exc:
            raise PredictionRepositoryError(f"Invalid diagnostic value for {feature_name}.") from exc
        if not math.isfinite(feature_value) or feature_value < 0.0:
            raise PredictionRepositoryError(f"Invalid diagnostic value for {feature_name}.")
        rows.append((feature_name, feature_value))
    return confidence, rows


def create_prediction(
    user_id: int,
    diagnosis: str,
    confidence: float,
    features: Mapping[str, Any],
    model_version: str | None = None,
    recipient_email: str | None = None,
    db_path=None,
) -> dict:
    """Atomically create a prediction and all of its 30 diagnostic feature rows."""
    confidence, feature_rows = _validate_prediction(user_id, diagnosis, confidence, features)
    if recipient_email is not None and (not isinstance(recipient_email, str) or len(recipient_email) > 254):
        raise PredictionRepositoryError("Recipient email must be at most 254 characters.")

    with transaction(db_path) as conn:
        cursor = execute_query(
            conn,
            """INSERT INTO predictions (user_id, diagnosis, confidence, model_version, recipient_email)
               VALUES (?, ?, ?, ?, ?)""",
            (user_id, diagnosis, confidence, model_version, recipient_email),
        )
        prediction_id = cursor.lastrowid
        conn.executemany(
            "INSERT INTO prediction_features (prediction_id, feature_name, feature_value) VALUES (?, ?, ?)",
            [(prediction_id, name, value) for name, value in feature_rows],
        )
        feature_count = execute_query(
            conn,
            "SELECT COUNT(*) FROM prediction_features WHERE prediction_id = ?",
            (prediction_id,),
        ).fetchone()[0]
        if feature_count != len(DIAGNOSTIC_FEATURES):
            raise PredictionRepositoryError("Prediction must persist exactly 30 diagnostic measurements.")
        # Read from this transaction before commit. A post-commit second
        # connection could fail after the insert succeeded and make callers
        # report a false failure that prompts a duplicate retry.
        row = execute_query(
            conn,
            """SELECT id, user_id, diagnosis, confidence, model_version, created_at, recipient_email
               FROM predictions WHERE id = ? AND user_id = ?""",
            (prediction_id, user_id),
        ).fetchone()
        if row is None:
            raise PredictionRepositoryError("Saved prediction could not be retrieved in its transaction.")
        record = dict(row)
    return record


def get_prediction_by_id(prediction_id: int, user_id: int, db_path=None) -> dict | None:
    """Retrieve a prediction only when it belongs to the supplied user."""
    with connection(db_path) as conn:
        row = execute_query(
            conn,
            """SELECT id, user_id, diagnosis, confidence, model_version, created_at, recipient_email
               FROM predictions WHERE id = ? AND user_id = ?""",
            (prediction_id, user_id),
        ).fetchone()
    return dict(row) if row else None


def get_predictions_by_user(
    user_id: int,
    limit: int = 20,
    offset: int = 0,
    diagnosis: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    db_path=None,
) -> list[dict]:
    """Return a paged, user-scoped history without recipient email addresses."""
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise PredictionRepositoryError("A valid authenticated user ID is required.")
    clauses = ["user_id = ?"]
    parameters: list[Any] = [user_id]
    if diagnosis is not None:
        if diagnosis not in {"B", "M"}:
            raise PredictionRepositoryError("Diagnosis filter must be B or M.")
        clauses.append("diagnosis = ?")
        parameters.append(diagnosis)
    if date_from is not None:
        clauses.append("DATE(created_at) >= DATE(?)")
        parameters.append(date_from)
    if date_to is not None:
        clauses.append("DATE(created_at) <= DATE(?)")
        parameters.append(date_to)
    parameters.extend((limit, offset))

    with connection(db_path) as conn:
        rows = execute_query(
            conn,
            """SELECT id, user_id, diagnosis, confidence, model_version, created_at
               FROM predictions WHERE """ + " AND ".join(clauses) +
            " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            parameters,
        ).fetchall()
    return [dict(row) for row in rows]


def get_prediction_features(prediction_id: int, user_id: int, db_path=None) -> dict[str, float] | None:
    """Retrieve exactly the requested user's measurement map, or None if not owned."""
    with connection(db_path) as conn:
        owner = execute_query(
            conn,
            "SELECT 1 FROM predictions WHERE id = ? AND user_id = ?",
            (prediction_id, user_id),
        ).fetchone()
        if owner is None:
            return None
        rows = execute_query(
            conn,
            """SELECT feature_name, feature_value FROM prediction_features
               WHERE prediction_id = ? ORDER BY id""",
            (prediction_id,),
        ).fetchall()
    features = {row["feature_name"]: float(row["feature_value"]) for row in rows}
    if len(features) != len(DIAGNOSTIC_FEATURES) or set(features) != set(DIAGNOSTIC_FEATURES):
        raise PredictionRepositoryError("Stored prediction does not contain exactly 30 diagnostic features.")
    return features


def delete_prediction(prediction_id: int, user_id: int, db_path=None) -> bool:
    """Delete only an owned prediction; feature rows are removed by FK cascade."""
    with transaction(db_path) as conn:
        cursor = execute_query(
            conn,
            "DELETE FROM predictions WHERE id = ? AND user_id = ?",
            (prediction_id, user_id),
        )
    return cursor.rowcount == 1


def get_total_prediction_count(user_id: int, db_path=None) -> int:
    with connection(db_path) as conn:
        row = execute_query(
            conn,
            "SELECT COUNT(*) FROM predictions WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    return int(row[0])


def get_diagnosis_counts(user_id: int, db_path=None) -> dict[str, int]:
    with connection(db_path) as conn:
        rows = execute_query(
            conn,
            "SELECT diagnosis, COUNT(*) AS total FROM predictions WHERE user_id = ? GROUP BY diagnosis",
            (user_id,),
        ).fetchall()
    result = {"B": 0, "M": 0}
    result.update({row["diagnosis"]: int(row["total"]) for row in rows})
    return result
