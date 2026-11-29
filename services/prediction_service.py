"""Validated inference for the bundled breast cancer classifier."""

from __future__ import annotations

import logging
import math
import pickle
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

DIAGNOSTIC_FEATURES = (
    "radius_mean",
    "texture_mean",
    "perimeter_mean",
    "area_mean",
    "smoothness_mean",
    "compactness_mean",
    "concavity_mean",
    "concave_points_mean",
    "symmetry_mean",
    "fractal_dimension_mean",
    "radius_se",
    "texture_se",
    "perimeter_se",
    "area_se",
    "smoothness_se",
    "compactness_se",
    "concavity_se",
    "concave_points_se",
    "symmetry_se",
    "fractal_dimension_se",
    "radius_worst",
    "texture_worst",
    "perimeter_worst",
    "area_worst",
    "smoothness_worst",
    "compactness_worst",
    "concavity_worst",
    "concave_points_worst",
    "symmetry_worst",
    "fractal_dimension_worst",
)
MODEL_FEATURES = ("id", *DIAGNOSTIC_FEATURES)  # Legacy root model schema.
SUPPORTED_MODEL_SCHEMAS = {MODEL_FEATURES, DIAGNOSTIC_FEATURES}
MODEL_CLASSES = {"B", "M"}


class PredictionInputError(ValueError):
    """Raised when the diagnostic feature mapping is incomplete or invalid."""


class ModelLoadError(RuntimeError):
    """Raised when the serialized estimator cannot be loaded or validated."""


class PredictionError(RuntimeError):
    """Raised when the estimator returns an invalid prediction result."""


class PredictionService:
    """Load and call the existing estimator using its saved feature schema."""

    def __init__(self, model_path: str | Path, model: Any | None = None):
        self.model_path = Path(model_path)
        self._model = model

    def load_model(self):
        if self._model is not None:
            return self._model

        try:
            with self.model_path.open("rb") as model_file:
                model = pickle.load(model_file)
        except Exception as exc:
            logger.exception("Unable to load prediction model from %s", self.model_path)
            raise ModelLoadError("The prediction model could not be loaded.") from exc

        self._validate_model_schema(model)
        self._model = model
        return model

    @staticmethod
    def _validate_model_schema(model):
        names = getattr(model, "feature_names_in_", None)
        count = getattr(model, "n_features_in_", None)
        classes = getattr(model, "classes_", None)
        model_features = tuple(str(name) for name in names) if names is not None else ()
        if model_features not in SUPPORTED_MODEL_SCHEMAS:
            raise ModelLoadError("The saved model feature schema does not match the application schema.")
        if count != len(model_features) or len(set(model_features)) != len(model_features):
            raise ModelLoadError("The saved model has an invalid number of input features.")
        class_labels = {str(value) for value in classes} if classes is not None else set()
        if class_labels not in (MODEL_CLASSES, {"0", "1"}):
            raise ModelLoadError("The saved model must support B/M labels or the documented 0/1 encoding.")
        if not callable(getattr(model, "predict", None)) or not callable(getattr(model, "predict_proba", None)):
            raise ModelLoadError("The saved model must provide predict() and predict_proba().")

    @staticmethod
    def validate_features(features: Mapping[str, Any]) -> dict[str, float]:
        if not isinstance(features, Mapping):
            raise PredictionInputError("Diagnostic input must be a feature mapping.")

        supplied = set(features)
        expected = set(DIAGNOSTIC_FEATURES)
        missing = [name for name in DIAGNOSTIC_FEATURES if name not in supplied]
        unexpected = sorted(str(name) for name in supplied - expected)
        if missing or unexpected:
            details = []
            if missing:
                details.append("missing: " + ", ".join(missing))
            if unexpected:
                details.append("unexpected: " + ", ".join(unexpected))
            raise PredictionInputError("Provide exactly the 30 diagnostic measurements (" + "; ".join(details) + ").")

        empty_values = [
            name for name in DIAGNOSTIC_FEATURES
            if features[name] is None or (isinstance(features[name], str) and not features[name].strip())
        ]
        if empty_values:
            raise PredictionInputError("Missing diagnostic measurements: " + ", ".join(empty_values) + ".")

        validated = {}
        for name in DIAGNOSTIC_FEATURES:
            raw_value = features[name]
            try:
                value = float(raw_value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise PredictionInputError(f"Invalid numeric measurement: {name}.") from exc
            if not math.isfinite(value):
                raise PredictionInputError(f"Measurement must be a finite number: {name}.")
            if value < 0:
                raise PredictionInputError(f"Measurement cannot be negative: {name}.")
            validated[name] = value
        if not any(validated.values()):
            raise PredictionInputError("All diagnostic measurements are zero; provide measured values.")
        return validated

    def predict(self, features: Mapping[str, Any]) -> dict[str, Any]:
        validated = self.validate_features(features)
        model = self.load_model()
        self._validate_model_schema(model)

        model_features = tuple(str(name) for name in model.feature_names_in_)
        row = {"id": 0.0, **validated}
        input_frame = pd.DataFrame([[row[name] for name in model_features]], columns=model_features)
        try:
            predicted_values = np.asarray(model.predict(input_frame)).reshape(-1)
            probabilities = np.asarray(model.predict_proba(input_frame), dtype=float)
        except Exception as exc:
            logger.exception("Prediction model inference failed")
            raise PredictionError("The prediction model could not process this input.") from exc

        classes = [str(value) for value in model.classes_]
        label_for = {"0": "B", "1": "M"} if set(classes) == {"0", "1"} else {value: value for value in classes}
        if predicted_values.shape != (1,) or str(predicted_values[0]) not in label_for:
            raise PredictionError("The prediction model returned an invalid class.")
        if probabilities.shape != (1, len(classes)):
            raise PredictionError("The prediction model returned an invalid probability shape.")
        row_probabilities = probabilities[0]
        if not np.isfinite(row_probabilities).all() or (row_probabilities < 0).any() or (row_probabilities > 1).any():
            raise PredictionError("The prediction model returned probabilities outside [0, 1].")
        if not np.isclose(row_probabilities.sum(), 1.0, rtol=1e-5, atol=1e-7):
            raise PredictionError("The prediction model returned probabilities that do not sum to 1.")

        predicted_class = label_for[str(predicted_values[0])]
        probability_class = label_for[classes[int(np.argmax(row_probabilities))]]
        if predicted_class != probability_class:
            raise PredictionError("Predicted class does not match the highest model probability.")

        class_probabilities = {
            label_for[name]: float(row_probabilities[index]) for index, name in enumerate(classes)
        }
        return {
            "predicted_class": predicted_class,
            "confidence": class_probabilities[predicted_class],
            "probabilities": class_probabilities,
            "features": validated,
        }
