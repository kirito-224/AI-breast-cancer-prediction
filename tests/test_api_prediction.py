import sqlite3

import pytest

import app as flask_app
from database import db
from repositories import prediction_repository
from services.prediction_service import ModelLoadError, PredictionError


def test_valid_request_persists_prediction_and_returns_201(api_client, api_csrf, api_features, api_database_path):
    response = api_client.post("/api/v1/predict", json=api_features, headers={"X-CSRF-Token": api_csrf})
    assert response.status_code == 201
    assert response.json["success"] is True
    data = response.json["data"]
    assert data["diagnosis"] in {"B", "M"}
    assert 0 <= data["confidence"] <= 100
    assert data["confidence_unit"] == "percent"
    record = prediction_repository.get_prediction_by_id(data["prediction_id"], 1, api_database_path)
    assert record is not None
    assert len(prediction_repository.get_prediction_features(data["prediction_id"], 1, api_database_path)) == 30
    assert "user_id" not in data


@pytest.mark.parametrize("mutate", [
    lambda data: data.pop("area_mean"),
    lambda data: data.update({"extra": 3}),
    lambda data: data.update({"radius_mean": None}),
    lambda data: data.update({"radius_mean": "not numeric"}),
    lambda data: data.update({"radius_mean": True}),
    lambda data: data.update({"radius_mean": float("nan")}),
    lambda data: data.update({"radius_mean": float("inf")}),
    lambda data: data.update({"radius_mean": -1}),
])
def test_invalid_feature_payload_returns_422(api_client, api_csrf, api_features, mutate):
    mutate(api_features)
    response = api_client.post("/api/v1/predict", json=api_features, headers={"X-CSRF-Token": api_csrf})
    assert response.status_code == 422
    assert response.json["success"] is False
    assert response.json["error"]["code"] == "VALIDATION_ERROR"


def test_prediction_requires_json_authentication_and_csrf(api_client, api_csrf, api_features):
    assert api_client.post("/api/v1/predict", data="{}", headers={"X-CSRF-Token": api_csrf}).status_code == 415
    malformed = api_client.post(
        "/api/v1/predict", data="{bad json", content_type="application/json",
        headers={"X-CSRF-Token": api_csrf},
    )
    assert malformed.status_code == 400
    null_body = api_client.post(
        "/api/v1/predict", data="null", content_type="application/json",
        headers={"X-CSRF-Token": api_csrf},
    )
    assert null_body.status_code == 422
    assert api_client.post("/api/v1/predict", json=api_features).status_code == 403
    with api_client.session_transaction() as session:
        session.pop("user_id")
    response = api_client.post("/api/v1/predict", json=api_features)
    assert response.status_code == 401
    assert response.is_json


def test_prediction_oversized_body_is_clean_json_error(api_client, api_csrf, api_features):
    payload = __import__("json").dumps(api_features) + (" " * 70_000)
    response = api_client.post(
        "/api/v1/predict", data=payload, content_type="application/json",
        headers={"X-CSRF-Token": api_csrf},
    )
    assert response.status_code == 413
    assert response.json["error"]["code"] == "REQUEST_TOO_LARGE"
    assert response.headers["Cache-Control"] == "private, no-store"
    assert "werkzeug" not in response.get_data(as_text=True).lower()


def test_prediction_rate_limit_is_per_user_and_api_scoped(api_client, api_csrf, api_features, monkeypatch):
    monkeypatch.setitem(api_client.application.config, "API_PREDICT_RATE_LIMIT", 2)
    monkeypatch.setitem(api_client.application.config, "API_PREDICT_RATE_WINDOW_SECONDS", 60)
    for _ in range(2):
        response = api_client.post("/api/v1/predict", json=api_features, headers={"X-CSRF-Token": api_csrf})
        assert response.status_code == 201
    limited = api_client.post("/api/v1/predict", json=api_features, headers={"X-CSRF-Token": api_csrf})
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0
    assert limited.headers["Cache-Control"] == "private, no-store"
    assert api_client.get("/").status_code == 200
    # The API quota is confined to /api/v1/predict and does not block the legacy web route.
    assert api_client.post("/predict", data=api_features).status_code == 200
    with api_client.session_transaction() as session:
        session["user_id"] = 2
        session.pop("api_csrf_token", None)
    second_user_token = api_client.get("/api/v1/csrf-token").json["data"]["csrf_token"]
    second_user = api_client.post(
        "/api/v1/predict", json=api_features, headers={"X-CSRF-Token": second_user_token}
    )
    assert second_user.status_code == 201


def test_csrf_token_is_session_bound(api_client, api_features):
    token = api_client.get("/api/v1/csrf-token").json["data"]["csrf_token"]
    other = api_client.application.test_client()
    with other.session_transaction() as session:
        session["user_id"] = 2
    response = other.post("/api/v1/predict", json=api_features, headers={"X-CSRF-Token": token})
    assert response.status_code == 403


def test_common_cache_headers_cover_success_error_and_csrf(api_client):
    success = api_client.get("/api/v1/predictions")
    error = api_client.get("/api/v1/predictions?page=0")
    csrf = api_client.get("/api/v1/csrf-token")
    assert success.headers["Cache-Control"] == "private, no-store"
    assert error.headers["Cache-Control"] == "private, no-store"
    assert csrf.headers["Cache-Control"] == "private, no-store"
    assert api_client.options("/api/v1/predict").headers["Cache-Control"] == "private, no-store"
    assert api_client.get("/api/v1/not-a-route").headers["Cache-Control"] == "private, no-store"


def test_prediction_service_and_database_errors_are_safe(api_client, api_csrf, api_features, monkeypatch):
    class BrokenService:
        def predict(self, payload):
            raise PredictionError("private diagnostic stack")

    monkeypatch.setitem(flask_app.app.extensions, "prediction_service", BrokenService())
    response = api_client.post("/api/v1/predict", json=api_features, headers={"X-CSRF-Token": api_csrf})
    assert response.status_code == 500
    assert "private diagnostic stack" not in response.get_data(as_text=True)

    monkeypatch.setitem(flask_app.app.extensions, "prediction_service", flask_app.prediction_service)
    def fail_insert(*args, **kwargs):
        raise sqlite3.OperationalError("sensitive SQL detail")
    monkeypatch.setattr(prediction_repository, "create_prediction", fail_insert)
    response = api_client.post("/api/v1/predict", json=api_features, headers={"X-CSRF-Token": api_csrf})
    assert response.status_code == 500
    assert "sensitive SQL detail" not in response.get_data(as_text=True)


def test_model_load_error_returns_503(api_client, api_csrf, api_features, monkeypatch):
    class BrokenService:
        def predict(self, payload):
            raise ModelLoadError("internal model path")
    monkeypatch.setitem(flask_app.app.extensions, "prediction_service", BrokenService())
    response = api_client.post("/api/v1/predict", json=api_features, headers={"X-CSRF-Token": api_csrf})
    assert response.status_code == 503
    assert "internal model path" not in response.get_data(as_text=True)


def test_client_cannot_choose_prediction_owner(api_client, api_csrf, api_features):
    api_features["user_id"] = 2
    response = api_client.post("/api/v1/predict", json=api_features, headers={"X-CSRF-Token": api_csrf})
    assert response.status_code == 422
    assert response.json["error"]["code"] == "VALIDATION_ERROR"
