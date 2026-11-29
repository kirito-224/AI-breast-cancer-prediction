import json

import routes.api.model as model_routes


def test_metadata_and_metrics_use_artifacts(api_client):
    metadata = api_client.get("/api/v1/model/metadata")
    assert metadata.status_code == 200
    data = metadata.json["data"]
    assert data["model_name"] == "Logistic Regression"
    assert data["input_feature_count"] == 30
    assert data["model_version"]
    assert "C:\\" not in metadata.get_data(as_text=True)

    metrics = api_client.get("/api/v1/model/metrics")
    assert metrics.status_code == 200
    assert 0 <= metrics.json["data"]["metrics"]["recall_malignant"] <= 1
    assert metrics.json["data"]["confusion_matrix"] == [[71, 1], [2, 40]]


def test_missing_and_malformed_model_artifacts_return_safe_503(api_client, tmp_path, monkeypatch):
    missing = tmp_path / "missing.json"
    monkeypatch.setitem(api_client.application.config, "MODEL_METADATA_PATH", str(missing))
    response = api_client.get("/api/v1/model/metadata")
    assert response.status_code == 503
    assert str(tmp_path) not in response.get_data(as_text=True)

    monkeypatch.setitem(api_client.application.config, "EVALUATION_REPORT_PATH", str(missing))
    response = api_client.get("/api/v1/model/metrics")
    assert response.status_code == 503

    malformed = tmp_path / "bad.json"
    malformed.write_text("{broken", encoding="utf-8")
    monkeypatch.setitem(api_client.application.config, "EVALUATION_REPORT_PATH", str(malformed))
    response = api_client.get("/api/v1/model/metrics")
    assert response.status_code == 503
    assert response.is_json


def test_metrics_are_allowlisted_and_nested_data_is_validated(api_client, tmp_path, monkeypatch):
    source = json.loads(model_routes.EVALUATION_PATH.read_text(encoding="utf-8"))
    source["unexpected_secret"] = r"D:\private\credentials.env"
    source["holdout_evaluation"]["metrics"]["internal_path"] = r"D:\private\model"
    source["dataset"]["secret"] = "do-not-return"
    artifact = tmp_path / "evaluation.json"
    artifact.write_text(json.dumps(source), encoding="utf-8")
    monkeypatch.setitem(api_client.application.config, "EVALUATION_REPORT_PATH", str(artifact))

    response = api_client.get("/api/v1/model/metrics")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "private" not in body
    assert "unexpected_secret" not in body
    assert set(response.json["data"]["metrics"]) == {
        "accuracy", "precision_malignant", "recall_malignant", "f1_malignant", "roc_auc_malignant"
    }
    assert set(response.json["data"]["evaluation_dataset"]) <= {
        "name", "rows", "columns_in_source", "class_counts"
    }

    source["holdout_evaluation"]["metrics"]["accuracy"] = float("nan")
    artifact.write_text(json.dumps(source), encoding="utf-8")
    invalid = api_client.get("/api/v1/model/metrics")
    assert invalid.status_code == 503

    source["holdout_evaluation"]["metrics"]["accuracy"] = "0.9"
    source["holdout_evaluation"]["confusion_matrix"] = [[1, "bad"], [0, 2]]
    artifact.write_text(json.dumps(source), encoding="utf-8")
    malformed_nested = api_client.get("/api/v1/model/metrics")
    assert malformed_nested.status_code == 503


def test_model_endpoints_require_authentication(api_client):
    with api_client.session_transaction() as session:
        session.pop("user_id")
    assert api_client.get("/api/v1/model/metadata").status_code == 401
    assert api_client.get("/api/v1/model/metrics").status_code == 401
