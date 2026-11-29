import sqlite3

import pytest
from werkzeug.security import generate_password_hash

import app as flask_app
from database import db
from repositories import prediction_repository
from services.prediction_service import DIAGNOSTIC_FEATURES


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "route-test.db"
    db.init_db(path)
    with db.transaction(path) as conn:
        conn.execute(
            "INSERT INTO users(name,email,password,role) VALUES (?,?,?,?)",
            ("Test User", "test@example.invalid", generate_password_hash("TestPass123"), "user"),
        )
    old_path = flask_app.app.config.get("DATABASE")
    flask_app.app.config.update(TESTING=True, DATABASE=str(path))
    flask_app._initialized_database_paths.add(str(path.resolve()))
    monkeypatch.setattr(flask_app, "MAIL_SENDER", "sender@example.invalid")
    monkeypatch.setattr(flask_app, "MAIL_PASSWORD", "test-password")
    with flask_app.app.test_client() as test_client:
        with test_client.session_transaction() as session:
            session["user_id"] = 1
            session["user_name"] = "Test User"
            session["user_role"] = "user"
        yield test_client
    flask_app.app.config["DATABASE"] = old_path
    flask_app._initialized_database_paths.discard(str(path.resolve()))


def valid_form():
    data = {name: "1.0" for name in DIAGNOSTIC_FEATURES}
    data.update({"patient_name": "", "patient_age": "", "patient_email": ""})
    return data


def test_predict_route_rejects_incomplete_diagnostic_input_and_clears_legacy_cookie(client):
    with client.session_transaction() as session:
        session["prediction"] = {"result": "stale"}
        session["visualization_data"] = {"stale": 1}

    response = client.post("/predict", data={"patient_name": ""})

    assert response.status_code == 400
    assert b"Missing diagnostic measurements" in response.data
    with client.session_transaction() as session:
        assert "prediction" not in session
        assert "visualization_data" not in session


def test_predict_persists_record_and_only_prediction_id_in_session(client):
    response = client.post("/predict", data=valid_form())

    assert response.status_code == 200
    prediction_id = int(response.headers["X-Prediction-ID"])
    assert b"Breast Cancer Prediction:" in response.data
    with client.session_transaction() as session:
        assert session["last_prediction_id"] == prediction_id
        assert "prediction" not in session
        assert "visualization_data" not in session

    features = prediction_repository.get_prediction_features(prediction_id, 1, client.application.config["DATABASE"])
    record = prediction_repository.get_prediction_by_id(prediction_id, 1, client.application.config["DATABASE"])
    assert set(features) == set(DIAGNOSTIC_FEATURES)
    assert record["diagnosis"] in {"B", "M"}
    assert record["recipient_email"] is None


def test_prediction_routes_are_owner_scoped_and_pdf_uses_saved_record(client):
    response = client.post("/predict", data=valid_form())
    prediction_id = int(response.headers["X-Prediction-ID"])

    pdf = client.get(f"/generate_pdf?prediction_id={prediction_id}")
    assert pdf.status_code == 200
    assert pdf.headers["Content-Type"] == "application/pdf"
    assert pdf.data.startswith(b"%PDF")

    with client.session_transaction() as session:
        session["user_id"] = 2
    denied = client.get(f"/generate_pdf?prediction_id={prediction_id}")
    assert denied.status_code == 404


def test_email_report_uses_saved_prediction_and_mocked_smtp(client, monkeypatch):
    client.post("/predict", data={**valid_form(), "patient_email": "recipient@example.invalid"})
    with client.session_transaction() as session:
        prediction_id = session["last_prediction_id"]
    sent = {}

    class FakeSMTP:
        def __init__(self, server, port):
            sent["server"] = (server, port)
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def starttls(self):
            pass
        def login(self, sender, password):
            pass
        def send_message(self, message):
            sent["to"] = message["To"]
            sent["attachment"] = message.get_payload()[-1].get_payload(decode=True)

    monkeypatch.setattr(flask_app.smtplib, "SMTP", FakeSMTP)
    response = client.post("/send_email_report", json={"prediction_id": prediction_id})
    assert response.status_code == 200
    assert response.json["success"] is True
    assert sent["to"] == "recipient@example.invalid"
    assert sent["attachment"].startswith(b"%PDF")


def test_authentication_routes_continue_to_use_database(client):
    # Existing login, signup, and password-reset records remain operational.
    user = flask_app.get_user_by_email("test@example.invalid")
    token = flask_app.generate_reset_token(user[0])
    assert flask_app.verify_reset_token(token) == user[0]

    client.get("/logout")
    login = client.post("/login", data={"email": "test@example.invalid", "password": "TestPass123"})
    assert login.status_code == 302
    with client.session_transaction() as session:
        assert session["user_id"] == user[0]

    signup = client.post("/signup", data={
        "name": "New User", "email": "new@example.invalid", "password": "NewPass123",
        "confirm_password": "NewPass123", "role": "user", "terms": "on",
    })
    assert signup.status_code == 302
    assert flask_app.get_user_by_email("new@example.invalid") is not None

    reset = client.post("/reset-password?token=" + token, data={
        "password": "ResetPass123", "confirm_password": "ResetPass123",
    })
    assert reset.status_code == 302
    assert flask_app.verify_reset_token(token) is None
