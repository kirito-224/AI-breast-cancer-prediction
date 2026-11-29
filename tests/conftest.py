"""Isolated fixtures for API tests; never point tests at the local user database."""

import pytest
from werkzeug.security import generate_password_hash

import app as flask_app
from database import db


@pytest.fixture
def api_client(tmp_path, monkeypatch):
    path = db.init_db(tmp_path / "api-test.db")
    with db.transaction(path) as conn:
        for name, email in (("API One", "api-one@example.invalid"), ("API Two", "api-two@example.invalid")):
            conn.execute(
                "INSERT INTO users(name,email,password,role) VALUES (?,?,?,?)",
                (name, email, generate_password_hash("Example123"), "user"),
            )
    monkeypatch.setitem(flask_app.app.config, "TESTING", True)
    monkeypatch.setitem(flask_app.app.config, "WTF_CSRF_ENABLED", False)
    monkeypatch.setitem(flask_app.app.config, "DATABASE", str(path))
    flask_app._initialized_database_paths.add(str(path.resolve()))
    with flask_app.app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = 1
            session["user_name"] = "API One"
            session["user_role"] = "user"
        yield client
    flask_app._initialized_database_paths.discard(str(path.resolve()))


@pytest.fixture
def api_database_path(api_client):
    return api_client.application.config["DATABASE"]


@pytest.fixture
def api_features():
    from services.prediction_service import DIAGNOSTIC_FEATURES
    return {feature: 1.0 for feature in DIAGNOSTIC_FEATURES}


@pytest.fixture
def api_csrf(api_client):
    response = api_client.get("/api/v1/csrf-token")
    assert response.status_code == 200
    return response.json["data"]["csrf_token"]
