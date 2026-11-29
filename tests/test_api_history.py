from repositories.prediction_repository import create_prediction
from services.prediction_service import DIAGNOSTIC_FEATURES


def test_history_pagination_empty_and_user_isolation(api_client, api_csrf, api_features):
    empty = api_client.get("/api/v1/predictions")
    assert empty.status_code == 200
    assert empty.json["data"]["total"] == 0

    api_client.post("/api/v1/predict", json=api_features, headers={"X-CSRF-Token": api_csrf})
    other = create_prediction(2, "M", 0.8, {name: 2.0 for name in DIAGNOSTIC_FEATURES},
                              db_path=api_client.application.config["DATABASE"])
    response = api_client.get("/api/v1/predictions?page=1&per_page=1")
    assert response.status_code == 200
    assert response.json["data"]["total"] == 1
    assert response.json["data"]["per_page"] == 1
    assert len(response.json["data"]["items"]) == 1
    assert all("user_id" not in item for item in response.json["data"]["items"])
    assert api_client.get(f"/api/v1/predictions/{other['id']}").status_code == 404


def test_history_detail_and_query_validation(api_client, api_csrf, api_features):
    created = api_client.post("/api/v1/predict", json=api_features, headers={"X-CSRF-Token": api_csrf})
    prediction_id = created.json["data"]["prediction_id"]
    detail = api_client.get(f"/api/v1/predictions/{prediction_id}")
    assert detail.status_code == 200
    assert detail.json["data"]["prediction_id"] == prediction_id
    assert "features" not in detail.json["data"]
    assert "recipient_email" not in detail.json["data"]
    diagnosis_filter = api_client.get("/api/v1/predictions?diagnosis=" + detail.json["data"]["diagnosis"])
    date_filter = api_client.get("/api/v1/predictions?date_from=" + detail.json["data"]["created_at"][:10])
    assert diagnosis_filter.json["data"]["total"] == 1
    assert date_filter.json["data"]["total"] == 1
    assert api_client.get("/api/v1/predictions/not-an-id").status_code == 400
    assert api_client.get("/api/v1/predictions/0").status_code == 400
    assert api_client.get("/api/v1/predictions?page=0").status_code == 400
    assert api_client.get("/api/v1/predictions?page=10001").status_code == 400
    assert api_client.get("/api/v1/predictions?per_page=101").status_code == 400
    assert api_client.get("/api/v1/predictions?diagnosis=X").status_code == 400
    assert api_client.get("/api/v1/predictions?date_from=bad-date").status_code == 400
    assert api_client.get("/api/v1/predictions?diagnosis=B").status_code == 200
    assert api_client.get("/api/v1/predictions?date_from=2020-01-01&date_to=2019-01-01").status_code == 400


def test_history_requires_authentication(api_client):
    with api_client.session_transaction() as session:
        session.pop("user_id")
    response = api_client.get("/api/v1/predictions")
    assert response.status_code == 401


def test_api_routing_errors_are_json(api_client):
    not_found = api_client.get("/api/v1/not-a-route")
    wrong_method = api_client.post("/api/v1/analytics")
    assert not_found.status_code == 404 and not_found.is_json
    assert wrong_method.status_code == 405 and wrong_method.is_json
