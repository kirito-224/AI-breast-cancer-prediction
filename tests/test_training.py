import json

import pytest

from services.prediction_service import DIAGNOSTIC_FEATURES, PredictionService
from train_model import (
    LABEL_ENCODING,
    build_model_candidates,
    load_wdbc_dataset,
    stratified_split,
    train_and_evaluate,
)


def test_dataset_loader_extracts_ids_features_and_encoded_targets():
    ids, features, labels = load_wdbc_dataset()

    assert len(ids) == 569
    assert ids.is_unique
    assert tuple(features.columns) == DIAGNOSTIC_FEATURES
    assert features.shape == (569, 30)
    assert set(labels.unique()) == {0, 1}
    assert LABEL_ENCODING == {"B": 0, "M": 1}
    assert labels.value_counts().to_dict() == {0: 357, 1: 212}


def test_train_test_split_is_stratified_and_reproducible():
    _, features, labels = load_wdbc_dataset()
    first = stratified_split(features, labels)
    second = stratified_split(features, labels)

    x_train, x_test, y_train, y_test = first
    assert x_train.equals(second[0])
    assert x_test.equals(second[1])
    assert y_train.equals(second[2])
    assert y_test.equals(second[3])
    assert y_train.value_counts(normalize=True).to_dict() == pytest.approx(
        y_test.value_counts(normalize=True).to_dict(), abs=0.01
    )


def test_all_requested_candidate_models_have_pipeline_preprocessing():
    candidates = build_model_candidates()

    assert set(candidates) == {"Logistic Regression", "Random Forest", "SVM"}
    assert "scaler" in candidates["Logistic Regression"].named_steps
    assert "scaler" not in candidates["Random Forest"].named_steps
    assert "scaler" in candidates["SVM"].named_steps


def test_training_comparison_outputs_and_saved_model_are_service_compatible(tmp_path):
    report = train_and_evaluate(output_root=tmp_path)
    model_path = tmp_path / "models" / "model.pkl"
    metadata_path = tmp_path / "models" / "model_metadata.json"
    evaluation_path = tmp_path / "reports" / "evaluation_report.json"

    assert model_path.is_file()
    assert metadata_path.is_file()
    assert evaluation_path.is_file()
    assert (tmp_path / "reports" / "confusion_matrix.png").is_file()
    assert (tmp_path / "reports" / "roc_curve.png").is_file()

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    persisted_report = json.loads(evaluation_path.read_text(encoding="utf-8"))
    assert metadata["feature_names"] == list(DIAGNOSTIC_FEATURES)
    assert metadata["feature_order"] == list(DIAGNOSTIC_FEATURES)
    assert metadata["dataset"]["identifier_excluded_from_features"] is True
    assert set(persisted_report["cross_validation"]["model_comparison"]) == {
        "Logistic Regression", "Random Forest", "SVM"
    }
    assert report["selected_model"] in build_model_candidates()
    assert report["cross_validation"]["selection"]["selected_model"] == report["selected_model"]
    assert set(report["holdout_evaluation"]["metrics"]) == {
        "accuracy", "precision_malignant", "recall_malignant", "f1_malignant", "roc_auc_malignant"
    }
    assert all(0.0 <= value <= 1.0 for value in report["holdout_evaluation"]["metrics"].values())
    assert report["split"]["train_rows"] == 455
    assert report["split"]["test_rows"] == 114

    service = PredictionService(model_path)
    result = service.predict({name: "1.0" for name in DIAGNOSTIC_FEATURES})
    assert result["predicted_class"] in {"B", "M"}
    assert set(result["probabilities"]) == {"B", "M"}
    assert sum(result["probabilities"].values()) == pytest.approx(1.0)
    assert result["confidence"] == pytest.approx(result["probabilities"][result["predicted_class"]])
