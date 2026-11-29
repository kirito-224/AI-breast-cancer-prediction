from datetime import date

import pytest

from database import db
from repositories.prediction_repository import create_prediction
from services.history_service import (
    filter_predictions_by_date,
    get_paginated_history,
    get_prediction_analytics,
    get_prediction_details,
)
from services.prediction_service import DIAGNOSTIC_FEATURES


@pytest.fixture
def populated_db(tmp_path):
    path = db.init_db(tmp_path / "history.db")
    with db.transaction(path) as conn:
        conn.execute("INSERT INTO users(name,email,password,role) VALUES ('A','a@example.invalid','x','user')")
        conn.execute("INSERT INTO users(name,email,password,role) VALUES ('B','b@example.invalid','x','user')")
        conn.execute(
            "INSERT INTO predictions(user_id,diagnosis,confidence,model_version,created_at) VALUES (1,'M',0.9,'v1','2025-01-02 12:00:00')"
        )
        first_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            "INSERT INTO predictions(user_id,diagnosis,confidence,model_version,created_at) VALUES (1,'B',0.8,'v1','2025-01-03 12:00:00')"
        )
        second_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            "INSERT INTO predictions(user_id,diagnosis,confidence,model_version,created_at) VALUES (2,'B',0.7,'v1','2025-01-03 12:00:00')"
        )
    # Details require feature data; create first prediction through repository in a separate small DB below.
    return path, first_id, second_id


def test_history_filters_pagination_and_analytics_are_user_scoped(populated_db):
    path, _, _ = populated_db
    page = get_paginated_history(1, page=1, page_size=1, db_path=path)
    assert page["total"] == 2
    assert len(page["items"]) == 1
    assert page["items"][0]["diagnosis"] == "B"
    assert len(filter_predictions_by_date(1, date(2025, 1, 2), date(2025, 1, 2), db_path=path)) == 1
    summary = get_prediction_analytics(1, db_path=path)
    assert summary["total_count"] == 2
    assert summary["benign_count"] == 1
    assert summary["malignant_count"] == 1
    assert summary["average_confidence"] == pytest.approx(0.85)
    assert get_prediction_analytics(2, db_path=path)["total_count"] == 1


def test_details_require_ownership_and_exclude_recipient_email(tmp_path):
    path = db.init_db(tmp_path / "details.db")
    with db.transaction(path) as conn:
        conn.execute("INSERT INTO users(name,email,password,role) VALUES ('A','a@example.invalid','x','user')")
        conn.execute("INSERT INTO users(name,email,password,role) VALUES ('B','b@example.invalid','x','user')")
    record = create_prediction(
        1, "M", 0.9, {name: 1.0 for name in DIAGNOSTIC_FEATURES},
        recipient_email="secret@example.invalid", db_path=path
    )
    detail = get_prediction_details(1, record["id"], db_path=path)
    assert len(detail["features"]) == 30
    assert "recipient_email" not in detail
    assert get_prediction_details(2, record["id"], db_path=path) is None
