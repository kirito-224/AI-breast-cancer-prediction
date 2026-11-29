# AI Breast Cancer Prediction Prototype

An educational Flask application that demonstrates inference with a bundled scikit-learn classifier. It is **not clinically validated** and must not be used to diagnose, screen, or make treatment decisions.

## Features

- Flask authentication and profile management
- Prediction reports in PDF format
- Optional SMTP email delivery
- Visualizations for the prediction output
- A dedicated, validated prediction service for the saved model

## ML pipeline

`services/prediction_service.py` validates diagnostic input, builds a one-row pandas DataFrame in the saved model's exact feature order, runs `predict()` and `predict_proba()`, and checks that outputs are finite, within range, sum to one, and agree on the predicted class. The Flask route handles request and patient fields separately from the diagnostic feature mapping.

The bundled `model.pkl` is a fitted `sklearn.linear_model.LogisticRegression` with `max_iter=500`, `n_features_in_=31`, classes `B` and `M`, and `predict_proba()` support. Its ordered schema is:

1. `id` (the current model requires this column; the service supplies a fixed `0` because the application does not collect a dataset row ID)
2. The 30 diagnostic measurements, in this order:

   `radius_mean`, `texture_mean`, `perimeter_mean`, `area_mean`, `smoothness_mean`, `compactness_mean`, `concavity_mean`, `concave_points_mean`, `symmetry_mean`, `fractal_dimension_mean`,
   `radius_se`, `texture_se`, `perimeter_se`, `area_se`, `smoothness_se`, `compactness_se`, `concavity_se`, `concave_points_se`, `symmetry_se`, `fractal_dimension_se`,
   `radius_worst`, `texture_worst`, `perimeter_worst`, `area_worst`, `smoothness_worst`, `compactness_worst`, `concavity_worst`, `concave_points_worst`, `symmetry_worst`, `fractal_dimension_worst`.

No scaler or preprocessing pipeline is present in the serialized artifact. The repository does not include the training code or original dataset, so preprocessing that may have happened before serialization cannot be confirmed. The model's `id` input may also be a source of leakage; this cannot be evaluated without the training data and process. The service preserves the serialized schema and does not claim the model is reproducible or validated.

All 30 diagnostic values must be supplied as finite, non-negative numbers. Missing, extra, malformed, non-finite, or negative values are rejected; the service does not substitute defaults. The reported confidence is the unchanged `predict_proba()` value for the class predicted by the estimator. It is not a calibrated clinical probability.

The current form exposes only eight measurements; the other inputs are blank hidden fields. Therefore the form will return an incomplete-input error until the UI phase provides all required measurements. This is intentional: the previous hidden defaults created predictions from guessed measurements.

## Setup

```powershell
git clone https://github.com/SOUGATA2205/Automated-Breast-Cancer-Predictor.git
cd Automated-Breast-Cancer-Predictor
python -m pip install -r requirements.txt
```

Configure environment variables before running. `SECRET_KEY` should be a persistent, private random value, especially in deployment. SMTP variables are optional:

| Variable | Required | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | Deployment | Stable Flask session signing key. |
| `MAIL_SENDER` | Email features | SMTP account address. |
| `MAIL_PASSWORD` | Email features | SMTP credential or app password. |
| `MAIL_SERVER` | No | SMTP host; defaults to `smtp.gmail.com`. |
| `MAIL_PORT` | No | SMTP port; defaults to `587`. |
| `MAIL_SENDER_NAME` | No | Outgoing display name. |
| `SESSION_COOKIE_SECURE` | HTTPS deployment | Set to `true` when served over HTTPS. |

Example for a local PowerShell session:

```powershell
$env:SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
$env:MAIL_SENDER = "you@example.com"
# Provide MAIL_PASSWORD from a local secret store or hosting environment.
python app.py
```

Set a stable `SECRET_KEY` in the hosting provider's environment settings for deployment. Email features report that they are not configured until both mail credentials are provided. Never commit real credentials or a production secret key. `.env` and `.env.local` are excluded by `.gitignore`.

## Tests

Install pytest if it is not already available, then run:

```powershell
python -m pip install pytest
python -m pytest -q
```

Tests use synthetic numeric inputs only to verify schema handling and inference behavior; they do not represent patient data, training data, or model evaluation.

## Limitations and evaluation status

- The original training dataset and training script are not included. No accuracy, precision, recall, F1, ROC-AUC, or other performance metrics are claimed.
- The estimator is a bare Logistic Regression artifact without an embedded scaler or calibration model. Whether external preprocessing was used during training is unknown.
- The model expects an `id` feature. Its training role and any resulting leakage cannot be assessed without the original training process and data.
- Probabilities are raw model outputs and have not been clinically validated or calibrated.
- This educational prototype is not a medical device or substitute for professional judgment.

## Project structure

```text
app.py
services/
  prediction_service.py
tests/
  test_prediction_service.py
model.pkl
templates/
static/
```
