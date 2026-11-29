import pytest

import app as flask_app
from services.prediction_service import DIAGNOSTIC_FEATURES


@pytest.fixture
def client():
    flask_app.app.config.update(TESTING=True)
    with flask_app.app.test_client() as test_client:
        with test_client.session_transaction() as session:
            session["user_id"] = 1
            session["user_name"] = "Test User"
        yield test_client


def test_predict_route_rejects_incomplete_diagnostic_input(client):
    with client.session_transaction() as session:
        session["prediction"] = {"result": "stale"}
        session["visualization_data"] = {"stale": 1}

    response = client.post("/predict", data={"patient_name": "Test Patient"})

    assert response.status_code == 400
    assert b"Missing diagnostic measurements" in response.data
    with client.session_transaction() as session:
        assert "prediction" not in session
        assert "visualization_data" not in session


def test_predict_route_keeps_patient_fields_out_of_model_features(client):
    data = {name: "1.0" for name in DIAGNOSTIC_FEATURES}
    data.update({
        "patient_name": "Test Patient",
        "patient_age": "45",
        "patient_email": "test@example.invalid",
    })

    response = client.post("/predict", data=data)

    assert response.status_code == 200
    assert b"Breast Cancer Prediction:" in response.data
    with client.session_transaction() as session:
        assert len(session["prediction"]["features"]) == 30
        assert set(session["prediction"]["probabilities"]) == {"B", "M"}
