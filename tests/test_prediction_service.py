from pathlib import Path

import numpy as np
import pytest

from services.prediction_service import (
    DIAGNOSTIC_FEATURES,
    MODEL_FEATURES,
    ModelLoadError,
    PredictionError,
    PredictionInputError,
    PredictionService,
)


class StubModel:
    feature_names_in_ = np.asarray(MODEL_FEATURES)
    n_features_in_ = len(MODEL_FEATURES)
    classes_ = np.asarray(["B", "M"])

    def __init__(self, probabilities=(0.25, 0.75)):
        self.probabilities = np.asarray([probabilities], dtype=float)
        self.columns_seen = None

    def predict(self, frame):
        self.columns_seen = tuple(frame.columns)
        return np.asarray([self.classes_[int(np.argmax(self.probabilities[0]))]])

    def predict_proba(self, frame):
        self.columns_seen = tuple(frame.columns)
        return self.probabilities


@pytest.fixture
def valid_features():
    # Synthetic structural test input only; this is not training or patient data.
    return {name: "1.0" for name in DIAGNOSTIC_FEATURES}


def test_valid_input_uses_bundled_model_and_returns_its_probabilities(valid_features):
    service = PredictionService(Path(__file__).parents[1] / "model.pkl")

    result = service.predict(valid_features)

    assert result["predicted_class"] in {"B", "M"}
    assert set(result["probabilities"]) == {"B", "M"}
    assert sum(result["probabilities"].values()) == pytest.approx(1.0)
    assert result["confidence"] == pytest.approx(result["probabilities"][result["predicted_class"]])


def test_missing_feature_is_rejected(valid_features):
    valid_features.pop("area_mean")

    with pytest.raises(PredictionInputError, match="area_mean"):
        PredictionService("unused.pkl", model=StubModel()).predict(valid_features)


def test_insufficient_input_is_rejected():
    with pytest.raises(PredictionInputError, match="exactly the 30"):
        PredictionService("unused.pkl", model=StubModel()).predict({})


def test_all_zero_measurements_are_rejected(valid_features):
    valid_features.update({name: "0" for name in DIAGNOSTIC_FEATURES})

    with pytest.raises(PredictionInputError, match="All diagnostic measurements are zero"):
        PredictionService("unused.pkl", model=StubModel()).predict(valid_features)


def test_non_numeric_feature_is_rejected(valid_features):
    valid_features["radius_mean"] = "not-a-number"

    with pytest.raises(PredictionInputError, match="radius_mean"):
        PredictionService("unused.pkl", model=StubModel()).predict(valid_features)


def test_negative_measurement_is_rejected(valid_features):
    valid_features["area_worst"] = "-1"

    with pytest.raises(PredictionInputError, match="cannot be negative"):
        PredictionService("unused.pkl", model=StubModel()).predict(valid_features)


def test_extra_feature_is_rejected(valid_features):
    valid_features["id"] = "123"

    with pytest.raises(PredictionInputError, match="unexpected: id"):
        PredictionService("unused.pkl", model=StubModel()).predict(valid_features)


def test_non_finite_probability_output_is_rejected(valid_features):
    model = StubModel(probabilities=(float("nan"), 0.75))

    with pytest.raises(PredictionError, match=r"outside \[0, 1\]"):
        PredictionService("unused.pkl", model=model).predict(valid_features)


def test_probability_sum_must_be_one(valid_features):
    model = StubModel(probabilities=(0.2, 0.2))

    with pytest.raises(PredictionError, match="do not sum to 1"):
        PredictionService("unused.pkl", model=model).predict(valid_features)


def test_model_loading_failure_is_reported():
    service = PredictionService("missing-model.pkl")

    with pytest.raises(ModelLoadError, match="could not be loaded"):
        service.load_model()


def test_model_receives_exact_saved_feature_order(valid_features):
    model = StubModel()

    PredictionService("unused.pkl", model=model).predict(valid_features)

    assert model.columns_seen == MODEL_FEATURES
