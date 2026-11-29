"""Publicly shaped, authenticated model information endpoints."""

from __future__ import annotations

import hashlib
import json
import logging
import math
from pathlib import Path
from typing import Any

from flask import Blueprint, current_app

from routes.api.responses import error, success

logger = logging.getLogger(__name__)
blueprint = Blueprint("api_model", __name__)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
METADATA_PATH = PROJECT_ROOT / "models" / "model_metadata.json"
EVALUATION_PATH = PROJECT_ROOT / "reports" / "evaluation_report.json"
MODEL_PATH = PROJECT_ROOT / "models" / "model.pkl"


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _bounded_string(value: Any) -> str | None:
    if not isinstance(value, str) or not 0 < len(value) <= 100:
        return None
    if any(char in value for char in ("/", "\\", ":")) or any(ord(char) < 32 for char in value):
        return None
    return value


def _safe_metrics(report: dict[str, Any]) -> dict[str, Any] | None:
    holdout = report.get("holdout_evaluation")
    if not isinstance(holdout, dict):
        return None
    raw_metrics = holdout.get("metrics")
    if not isinstance(raw_metrics, dict):
        return None

    metric_keys = (
        "accuracy",
        "precision_malignant",
        "recall_malignant",
        "f1_malignant",
        "roc_auc_malignant",
    )
    metrics = {}
    for key in metric_keys:
        value = raw_metrics.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        value = float(value)
        if not math.isfinite(value) or not 0.0 <= value <= 1.0:
            return None
        metrics[key] = value

    public: dict[str, Any] = {"metrics": metrics}
    selected_model = _bounded_string(report.get("selected_model"))
    if selected_model:
        public["selected_model"] = selected_model

    labels = holdout.get("confusion_matrix_labels")
    matrix = holdout.get("confusion_matrix")
    if labels is not None or matrix is not None:
        if labels != ["B", "M"] or not isinstance(matrix, list) or len(matrix) != 2:
            return None
        clean_matrix = []
        for row in matrix:
            if not isinstance(row, list) or len(row) != 2:
                return None
            if any(isinstance(value, bool) or not isinstance(value, int) or value < 0 for value in row):
                return None
            clean_matrix.append(list(row))
        public["confusion_matrix_labels"] = ["B", "M"]
        public["confusion_matrix"] = clean_matrix

    dataset = report.get("dataset")
    if dataset is not None:
        if not isinstance(dataset, dict):
            return None
        clean_dataset: dict[str, Any] = {}
        if "name" in dataset:
            name = _bounded_string(dataset["name"])
            if name is None:
                return None
            clean_dataset["name"] = name
        for key in ("rows", "columns_in_source"):
            if key in dataset:
                value = dataset[key]
                if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                    return None
                clean_dataset[key] = value
        if "class_counts" in dataset:
            counts = dataset["class_counts"]
            if not isinstance(counts, dict) or set(counts) - {"B", "M"}:
                return None
            if any(isinstance(value, bool) or not isinstance(value, int) or value < 0 for value in counts.values()):
                return None
            clean_dataset["class_counts"] = {label: counts[label] for label in ("B", "M") if label in counts}
        public["evaluation_dataset"] = clean_dataset

    return public


@blueprint.get("/model/metadata")
def model_metadata():
    metadata = _read_json(Path(current_app.config.get("MODEL_METADATA_PATH", METADATA_PATH)))
    if metadata is None:
        return error("MODEL_METADATA_UNAVAILABLE", "Model metadata is unavailable.", 503)

    dataset = metadata.get("dataset") if isinstance(metadata.get("dataset"), dict) else {}
    training = metadata.get("training_configuration") if isinstance(metadata.get("training_configuration"), dict) else {}
    cv = training.get("cross_validation") if isinstance(training.get("cross_validation"), dict) else {}
    selection = training.get("model_selection") if isinstance(training.get("model_selection"), dict) else {}
    feature_names = metadata.get("feature_names")
    public = {
        "model_name": metadata.get("model_name"),
        "model_type": metadata.get("estimator"),
        "model_version": None,
        "input_feature_count": len(feature_names) if isinstance(feature_names, list) else None,
        "dataset": {
            key: dataset[key] for key in ("name", "rows", "columns_in_source", "class_counts") if key in dataset
        },
        "training": {
            key: training[key] for key in ("test_size", "split_random_state") if key in training
        },
        "cross_validation": {
            key: cv[key] for key in ("method", "n_splits", "random_state") if key in cv
        },
        "selected_model": selection.get("selected_model"),
    }
    model_path = Path(current_app.config.get("MODEL_ARTIFACT_PATH", MODEL_PATH))
    try:
        public["model_version"] = f"{public['model_name'] or 'model'}:{hashlib.sha256(model_path.read_bytes()).hexdigest()[:12]}"
    except OSError:
        public["model_version"] = None
    return success(public)


@blueprint.get("/model/metrics")
def model_metrics():
    report = _read_json(Path(current_app.config.get("EVALUATION_REPORT_PATH", EVALUATION_PATH)))
    if report is None:
        return error("MODEL_METRICS_UNAVAILABLE", "Model evaluation metrics are unavailable.", 503)
    public = _safe_metrics(report)
    if public is None:
        return error("MODEL_METRICS_UNAVAILABLE", "Model evaluation metrics are unavailable.", 503)
    return success(public)
