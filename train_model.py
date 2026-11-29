"""Compare, evaluate, and save a reproducible WDBC classifier pipeline."""

from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import platform
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import sklearn
from sklearn.base import clone
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)
from sklearn.model_selection import StratifiedKFold, cross_validate, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from services.prediction_service import DIAGNOSTIC_FEATURES

ROOT = Path(__file__).resolve().parent
DEFAULT_DATA_PATH = ROOT / "data" / "wdbc.data"
DEFAULT_NAMES_PATH = ROOT / "data" / "wdbc.names"
RANDOM_STATE = 42
TEST_SIZE = 0.2
N_SPLITS = 5
LABEL_ENCODING = {"B": 0, "M": 1}
LABEL_NAMES = {0: "B", 1: "M"}
WDBC_COLUMNS = ("id", "diagnosis", *DIAGNOSTIC_FEATURES)
COMPLEXITY_ORDER = {"Logistic Regression": 0, "SVM": 1, "Random Forest": 2}


def load_wdbc_dataset(
    data_path: str | Path = DEFAULT_DATA_PATH,
    names_path: str | Path = DEFAULT_NAMES_PATH,
) -> tuple[pd.Series, pd.DataFrame, pd.Series]:
    """Read the headerless WDBC file and return IDs, ordered features, and encoded labels."""
    data_path = Path(data_path)
    names_path = Path(names_path)
    if not data_path.is_file():
        raise FileNotFoundError(f"WDBC dataset not found: {data_path}")
    if not names_path.is_file():
        raise FileNotFoundError(f"WDBC documentation not found: {names_path}")

    documentation = " ".join(names_path.read_text(encoding="utf-8", errors="replace").split())
    required_documentation = (
        "Number of attributes: 32",
        "Diagnosis (M = malignant, B = benign)",
        "resulting in 30 features",
    )
    if not all(fragment in documentation for fragment in required_documentation):
        raise ValueError("wdbc.names does not document the expected 32-column WDBC schema.")

    # wdbc.names describes the field order: ID, diagnosis, then ten features
    # (mean, standard error, worst), each containing three measurements.
    raw = pd.read_csv(data_path, header=None)
    if raw.shape[1] != len(WDBC_COLUMNS):
        raise ValueError(f"Expected {len(WDBC_COLUMNS)} WDBC columns, found {raw.shape[1]}.")
    raw.columns = WDBC_COLUMNS
    if raw.isna().any().any():
        raise ValueError("WDBC dataset contains missing values.")
    if raw.duplicated().any():
        raise ValueError("WDBC dataset contains duplicate rows.")

    ids = pd.to_numeric(raw["id"], errors="raise")
    if ids.duplicated().any() or not np.isfinite(ids.to_numpy(dtype=float)).all():
        raise ValueError("WDBC identifiers must be unique finite numbers.")

    diagnosis = raw["diagnosis"].astype(str)
    if set(diagnosis.unique()) != set(LABEL_ENCODING):
        raise ValueError("WDBC diagnosis labels must be exactly B and M.")
    labels = diagnosis.map(LABEL_ENCODING).astype(int)

    features = raw.loc[:, DIAGNOSTIC_FEATURES].apply(pd.to_numeric, errors="raise")
    values = features.to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("WDBC diagnostic features contain non-finite values.")
    if (values < 0).any():
        raise ValueError("WDBC diagnostic features cannot be negative.")
    if tuple(features.columns) != DIAGNOSTIC_FEATURES:
        raise ValueError("WDBC feature ordering does not match the prediction service.")
    return ids, features, labels


def stratified_split(features, labels, test_size: float = TEST_SIZE, random_state: int = RANDOM_STATE):
    """Create the single outer holdout split used only for final evaluation."""
    return train_test_split(
        features,
        labels,
        test_size=test_size,
        random_state=random_state,
        stratify=labels,
    )


def build_model_candidates(random_state: int = RANDOM_STATE) -> dict[str, Pipeline]:
    """Return comparable classifier pipelines with algorithm-appropriate preprocessing."""
    return {
        "Logistic Regression": Pipeline([
            ("scaler", StandardScaler()),
            ("classifier", LogisticRegression(
                max_iter=2000, class_weight="balanced", random_state=random_state
            )),
        ]),
        "Random Forest": Pipeline([
            ("classifier", RandomForestClassifier(
                n_estimators=300,
                class_weight="balanced_subsample",
                random_state=random_state,
                n_jobs=1,
            )),
        ]),
        "SVM": Pipeline([
            ("scaler", StandardScaler()),
            ("classifier", SVC(
                C=1.0,
                kernel="rbf",
                class_weight="balanced",
                probability=True,
                random_state=random_state,
            )),
        ]),
    }


def compare_models_cv(features, labels, random_state: int = RANDOM_STATE, n_splits: int = N_SPLITS) -> dict:
    """Compare candidates using identical stratified folds; the holdout is never passed here."""
    cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=random_state)
    scoring = {
        "accuracy": "accuracy",
        "precision_malignant": "precision",
        "recall_malignant": "recall",
        "f1_malignant": "f1",
        "roc_auc_malignant": "roc_auc",
    }
    results = {}
    for name, estimator in build_model_candidates(random_state).items():
        scores = cross_validate(
            estimator,
            features,
            labels,
            cv=cv,
            scoring=scoring,
            return_train_score=True,
            n_jobs=1,
            error_score="raise",
        )
        result = {}
        for metric in scoring:
            test_scores = scores[f"test_{metric}"]
            train_scores = scores[f"train_{metric}"]
            result[metric] = {
                "mean": float(test_scores.mean()),
                "std": float(test_scores.std(ddof=1)),
                "train_mean": float(train_scores.mean()),
                "train_validation_gap": float(train_scores.mean() - test_scores.mean()),
            }
        results[name] = result
    return results


def select_model(cv_results: dict, n_splits: int = N_SPLITS) -> tuple[str, dict]:
    """Use CV recall with a one-standard-error guard, then F1/AUC/precision/generalization/complexity."""
    best_recall_model = max(
        cv_results,
        key=lambda name: cv_results[name]["recall_malignant"]["mean"],
    )
    best_recall = cv_results[best_recall_model]["recall_malignant"]["mean"]
    recall_se = cv_results[best_recall_model]["recall_malignant"]["std"] / np.sqrt(n_splits)
    recall_floor = best_recall - recall_se
    eligible = [
        name for name in cv_results
        if cv_results[name]["recall_malignant"]["mean"] >= recall_floor
    ]

    selected = max(
        eligible,
        key=lambda name: (
            cv_results[name]["f1_malignant"]["mean"],
            cv_results[name]["roc_auc_malignant"]["mean"],
            cv_results[name]["precision_malignant"]["mean"],
            -cv_results[name]["f1_malignant"]["std"],
            -COMPLEXITY_ORDER[name],
        ),
    )
    decision = {
        "method": "Among candidates within one standard error of the best CV malignant recall, maximize CV malignant F1, then ROC-AUC, precision, lower F1 variation, and lower model complexity.",
        "recall_reference_model": best_recall_model,
        "best_mean_cv_malignant_recall": float(best_recall),
        "recall_standard_error": float(recall_se),
        "eligible_candidates": eligible,
        "selected_model": selected,
    }
    return selected, decision


def holdout_evaluation(model, features, labels) -> dict:
    """Evaluate a model after CV selection, returning aggregate holdout metrics only."""
    predictions = model.predict(features)
    probabilities = model.predict_proba(features)
    classes = [int(label) for label in model.classes_]
    malignant_index = classes.index(1)
    malignant_probabilities = probabilities[:, malignant_index]
    matrix = confusion_matrix(labels, predictions, labels=[0, 1])
    metrics = {
        "accuracy": float(accuracy_score(labels, predictions)),
        "precision_malignant": float(precision_score(labels, predictions, pos_label=1, zero_division=0)),
        "recall_malignant": float(recall_score(labels, predictions, pos_label=1, zero_division=0)),
        "f1_malignant": float(f1_score(labels, predictions, pos_label=1, zero_division=0)),
        "roc_auc_malignant": float(roc_auc_score(labels, malignant_probabilities)),
    }
    return {
        "metrics": metrics,
        "confusion_matrix_labels": ["B", "M"],
        "confusion_matrix": matrix.tolist(),
        "classification_report": classification_report(
            labels,
            predictions,
            labels=[0, 1],
            target_names=["Benign (B)", "Malignant (M)"],
            output_dict=True,
            zero_division=0,
        ),
        "malignant_probabilities": malignant_probabilities,
    }


def save_evaluation_plots(matrix, labels, malignant_probabilities, metrics, reports_dir: Path) -> None:
    fig, axis = plt.subplots(figsize=(5, 4))
    ConfusionMatrixDisplay(confusion_matrix=np.asarray(matrix), display_labels=["Benign (B)", "Malignant (M)"]).plot(
        ax=axis, colorbar=False, cmap="Blues"
    )
    axis.set_title("WDBC Holdout Confusion Matrix")
    fig.tight_layout()
    fig.savefig(reports_dir / "confusion_matrix.png", dpi=160)
    plt.close(fig)

    false_positive_rate, true_positive_rate, _ = roc_curve(labels, malignant_probabilities, pos_label=1)
    fig, axis = plt.subplots(figsize=(5, 4))
    axis.plot(false_positive_rate, true_positive_rate, label=f"ROC AUC = {metrics['roc_auc_malignant']:.3f}")
    axis.plot([0, 1], [0, 1], linestyle="--", color="gray", label="Chance")
    axis.set(xlabel="False Positive Rate", ylabel="True Positive Rate", title="WDBC Holdout ROC Curve", xlim=(0, 1), ylim=(0, 1.02))
    axis.legend(loc="lower right")
    axis.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(reports_dir / "roc_curve.png", dpi=160)
    plt.close(fig)


def train_and_evaluate(
    data_path: str | Path = DEFAULT_DATA_PATH,
    names_path: str | Path = DEFAULT_NAMES_PATH,
    output_root: str | Path = ROOT,
) -> dict:
    """Compare candidates on training folds, evaluate once on holdout, and save the selected pipeline."""
    data_path = Path(data_path)
    names_path = Path(names_path)
    output_root = Path(output_root)
    ids, features, labels = load_wdbc_dataset(data_path, names_path)
    x_train, x_test, y_train, y_test = stratified_split(features, labels)

    cv_results = compare_models_cv(x_train, y_train)
    selected_name, selection = select_model(cv_results)
    selected_template = build_model_candidates()[selected_name]

    holdout_model = clone(selected_template).fit(x_train, y_train)
    holdout = holdout_evaluation(holdout_model, x_test, y_test)

    # After the one-time evaluation is complete, refit the selected configuration on all rows.
    final_model = clone(selected_template).fit(features, labels)
    dataset_info = {
        "name": "Wisconsin Diagnostic Breast Cancer (WDBC)",
        "data_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
        "documentation_sha256": hashlib.sha256(names_path.read_bytes()).hexdigest(),
        "rows": int(len(features)),
        "columns_in_source": len(WDBC_COLUMNS),
        "unique_ids": int(ids.nunique()),
        "class_counts": {
            label: int((labels == encoded).sum()) for label, encoded in LABEL_ENCODING.items()
        },
        "target": "diagnosis",
        "target_encoding": LABEL_ENCODING,
        "identifier_excluded_from_features": True,
    }
    model_metadata = {
        "model_name": selected_name,
        "estimator": "sklearn.pipeline.Pipeline",
        "pipeline_steps": list(final_model.named_steps),
        "classifier_parameters": final_model.named_steps["classifier"].get_params(deep=False),
        "feature_names": list(DIAGNOSTIC_FEATURES),
        "feature_order": list(DIAGNOSTIC_FEATURES),
        "class_labels": {str(encoded): label for label, encoded in LABEL_ENCODING.items()},
        "dataset": dataset_info,
        "training_configuration": {
            "test_size": TEST_SIZE,
            "split_random_state": RANDOM_STATE,
            "cross_validation": "StratifiedKFold",
            "cross_validation_splits": N_SPLITS,
            "cross_validation_random_state": RANDOM_STATE,
            "model_selection": selection,
            "final_refit_rows": int(len(features)),
            "final_refit_after_holdout_evaluation": True,
        },
        "cross_validation_metrics": cv_results[selected_name],
        "holdout_metrics": holdout["metrics"],
        "environment": {
            "python_version": platform.python_version(),
            "scikit_learn_version": sklearn.__version__,
            "pandas_version": pd.__version__,
            "numpy_version": np.__version__,
        },
        "limitations": [
            "Holdout metrics are from one split and are not clinical validation.",
            "The dataset is historical and does not establish performance on current clinical populations.",
            "This educational prototype is not a diagnostic system.",
        ],
    }
    evaluation_report = {
        "dataset": dataset_info,
        "split": {
            "method": "stratified train_test_split",
            "test_size": TEST_SIZE,
            "random_state": RANDOM_STATE,
            "train_rows": int(len(x_train)),
            "test_rows": int(len(x_test)),
            "train_class_counts": {LABEL_NAMES[label]: int(count) for label, count in y_train.value_counts().sort_index().items()},
            "test_class_counts": {LABEL_NAMES[label]: int(count) for label, count in y_test.value_counts().sort_index().items()},
        },
        "cross_validation": {
            "method": "StratifiedKFold",
            "n_splits": N_SPLITS,
            "random_state": RANDOM_STATE,
            "selection_rule": selection["method"],
            "model_comparison": cv_results,
            "selection": selection,
        },
        "selected_model": selected_name,
        "holdout_evaluation": {
            "metrics": holdout["metrics"],
            "confusion_matrix_labels": holdout["confusion_matrix_labels"],
            "confusion_matrix": holdout["confusion_matrix"],
            "classification_report": holdout["classification_report"],
        },
        "final_artifact_refit_rows": int(len(features)),
        "environment": model_metadata["environment"],
        "limitations": model_metadata["limitations"],
    }

    models_dir = output_root / "models"
    reports_dir = output_root / "reports"
    models_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    with (models_dir / "model.pkl").open("wb") as model_file:
        pickle.dump(final_model, model_file, protocol=pickle.HIGHEST_PROTOCOL)
    (models_dir / "model_metadata.json").write_text(
        json.dumps(model_metadata, indent=2) + "\n", encoding="utf-8"
    )
    (reports_dir / "evaluation_report.json").write_text(
        json.dumps(evaluation_report, indent=2) + "\n", encoding="utf-8"
    )
    save_evaluation_plots(
        holdout["confusion_matrix"],
        y_test.to_numpy(),
        holdout["malignant_probabilities"],
        holdout["metrics"],
        reports_dir,
    )
    return evaluation_report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA_PATH)
    parser.add_argument("--names", type=Path, default=DEFAULT_NAMES_PATH)
    parser.add_argument("--output-root", type=Path, default=ROOT)
    arguments = parser.parse_args()
    result = train_and_evaluate(arguments.data, arguments.names, arguments.output_root)
    print(json.dumps({
        "selected_model": result["selected_model"],
        "cross_validation": result["cross_validation"]["model_comparison"],
        "holdout_metrics": result["holdout_evaluation"]["metrics"],
    }, indent=2))
