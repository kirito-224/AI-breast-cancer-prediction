import sqlite3

from repositories.prediction_repository import create_prediction
from services.prediction_service import DIAGNOSTIC_FEATURES


def test_analytics_are_user_scoped_and_return_empty_aggregates(api_client, api_csrf, api_features):
    empty = api_client.get("/api/v1/analytics")
    assert empty.status_code == 200
    assert empty.json["data"]["total_count"] == 0

    api_client.post("/api/v1/predict", json=api_features, headers={"X-CSRF-Token": api_csrf})
    create_prediction(2, "M", 0.8, {name: 2.0 for name in DIAGNOSTIC_FEATURES},
                      db_path=api_client.application.config["DATABASE"])
    response = api_client.get("/api/v1/analytics")
    assert response.status_code == 200
    assert response.json["data"]["total_count"] == 1
    assert response.json["data"]["benign_count"] + response.json["data"]["malignant_count"] == 1


def test_analytics_date_validation_and_database_error(api_client, monkeypatch):
    assert api_client.get("/api/v1/analytics?date_from=bad-date").status_code == 400
    assert api_client.get("/api/v1/analytics?date_from=2020-01-01&date_to=2022-01-01").status_code == 400
    bounded = api_client.get("/api/v1/analytics")
    assert bounded.status_code == 200
    assert len(bounded.json["data"]["date_range_counts"]) == 0

    import routes.api.analytics as analytics_routes
    def fail(*args, **kwargs):
        raise sqlite3.OperationalError("private SQL")
    monkeypatch.setattr(analytics_routes, "get_prediction_analytics", fail)
    response = api_client.get("/api/v1/analytics")
    assert response.status_code == 500
    assert "private SQL" not in response.get_data(as_text=True)


def test_analytics_requires_authentication(api_client):
    with api_client.session_transaction() as session:
        session.pop("user_id")
    assert api_client.get("/api/v1/analytics").status_code == 401
