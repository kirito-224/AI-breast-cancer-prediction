# AI Breast Cancer Prediction Prototype

An educational Flask application that demonstrates inference with a bundled scikit-learn classifier. It is **not clinically validated** and must not be used to diagnose, screen, or make treatment decisions.

## Features

- Flask authentication and profile management
- Prediction reports in PDF format
- Optional SMTP email delivery
- Visualizations for the prediction output
- A dedicated, validated prediction service for the saved model

## ML pipeline

`train_model.py` reads the headerless `data/wdbc.data` file and validates its schema against `data/wdbc.names`. It separates ID, diagnosis, and diagnostic features; maps `B` to 0 and `M` to 1; and excludes ID from training. A reproducible stratified 80/20 split (`random_state=42`) reserves the test set for one final evaluation. Logistic Regression, Random Forest, and SVM are compared on the same five stratified folds from the training partition. Preprocessing is fitted inside each cross-validation pipeline, so validation and test rows do not affect scaling.

Model selection uses malignant recall with a one-standard-error rule. Among candidates within one standard error of the best mean CV malignant recall, it prefers higher malignant F1, then ROC-AUC, precision, lower F1 variation, and lower model complexity. The selected configuration is evaluated once on the holdout set, then refit on all 569 rows for the saved artifact. The holdout score is not used to select the model.

`services/prediction_service.py` validates all 30 diagnostic measurements, sends them in the saved pipeline's exact order, then checks the prediction and genuine `predict_proba()` output. The Flask route handles patient fields separately from the diagnostic feature mapping.

The app loads `models/model.pkl`, a complete fitted preprocessing and classification pipeline. The estimator uses numeric classes 0 and 1; the prediction service maps them to `B` and `M` and returns their actual model probabilities. The previous `model.pkl` remains at the repository root as an untouched backup; it expects a legacy schema including `id`. The new model accepts exactly the 30 diagnostic feature names, in this order:

   `radius_mean`, `texture_mean`, `perimeter_mean`, `area_mean`, `smoothness_mean`, `compactness_mean`, `concavity_mean`, `concave_points_mean`, `symmetry_mean`, `fractal_dimension_mean`,
   `radius_se`, `texture_se`, `perimeter_se`, `area_se`, `smoothness_se`, `compactness_se`, `concavity_se`, `concave_points_se`, `symmetry_se`, `fractal_dimension_se`,
   `radius_worst`, `texture_worst`, `perimeter_worst`, `area_worst`, `smoothness_worst`, `compactness_worst`, `concavity_worst`, `concave_points_worst`, `symmetry_worst`, `fractal_dimension_worst`.

The CV comparison and holdout results are saved in `reports/evaluation_report.json`; `reports/confusion_matrix.png` and `reports/roc_curve.png` show the selected model's holdout results.

| Model | CV accuracy | CV malignant precision | CV malignant recall | CV malignant F1 | CV malignant ROC-AUC |
| --- | ---: | ---: | ---: | ---: | ---: |
| Logistic Regression | 0.9714 | 0.9650 | 0.9588 | 0.9616 | 0.9954 |
| Random Forest | 0.9626 | 0.9707 | 0.9294 | 0.9489 | 0.9881 |
| SVM | 0.9692 | 0.9646 | 0.9529 | 0.9583 | 0.9948 |

Logistic Regression was selected: it had the highest mean CV malignant recall and, among candidates within one standard error of that recall, the best malignant F1, precision, and ROC-AUC. It is also simpler than the RBF SVM. Random Forest had a larger train-to-validation gap and lower validation malignant recall.

On the untouched 114-row holdout, Logistic Regression scored accuracy **0.9737**, malignant precision **0.9756**, malignant recall **0.9524**, malignant F1 **0.9639**, and malignant ROC-AUC **0.9954**. Its confusion matrix (actual rows, predicted columns, `B`, `M` order) is `[[71, 1], [2, 40]]`. These are results from one historical dataset split, not clinical validation or evidence of performance on other populations.

All 30 diagnostic values must be supplied as finite, non-negative numbers. Missing, extra, malformed, non-finite, or negative values are rejected; the service does not substitute defaults. The reported confidence is the unchanged `predict_proba()` value for the class predicted by the estimator. It is not a calibrated clinical probability.

The current form exposes only eight measurements; the other inputs are blank hidden fields. Therefore the form returns an incomplete-input error until a later UI phase provides all required measurements. The existing hidden defaults were removed because they created predictions from guessed values.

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

Train or reproduce the model and evaluation reports with:

```powershell
python train_model.py
```

Training tests use synthetic numeric inputs for service compatibility checks. Model evaluation uses the WDBC holdout split; neither provides clinical validation.

## Limitations

- Metrics come from one fixed, stratified holdout split and can vary with other splits.
- Probabilities are model outputs and have not been clinically calibrated.
- The WDBC dataset is historical and does not establish performance on current clinical populations.
- This educational prototype is not a medical device or substitute for professional judgment.

## Phase 3: prediction history and database

The application uses SQLite through `database/db.py`; no ORM is used. On the first request, it adds the prediction tables and indexes to the configured database. Existing `users` and `password_resets` tables and their rows are retained. Set `APP_DATABASE_PATH` to use a database path other than the default root-level `users.db`.

Each successful prediction is stored atomically with its diagnosis, model version, confidence, and exactly 30 ordered diagnostic measurements. User ownership is enforced on history and report retrieval. Prediction features cascade only when their prediction is deleted; user deletion is restricted while prediction records exist. History filters, pagination, and summary analytics are scoped to the authenticated user.

The session stores the latest prediction ID only. Names, age, gender, contact number, blood group, and diagnostic measurements are not stored in the session. To preserve the existing email-report action without changing the frontend, a valid optional report recipient address is stored with that prediction; it is excluded from history and PDF report data. Database files and credentials are excluded from version control. Tests create isolated temporary databases and do not use the local account database.

## Project structure

```text
data/
  wdbc.data
  wdbc.names
models/
  model_metadata.json
  model.pkl
reports/
  confusion_matrix.png
  evaluation_report.json
  roc_curve.png
app.py
train_model.py
services/
  history_service.py
  prediction_service.py
database/
  db.py
  schema.sql
repositories/
  prediction_repository.py
tests/
  test_database.py
  test_history_service.py
  test_prediction_repository.py
  test_prediction_service.py
  test_prediction_route.py
  test_training.py
model.pkl  # original backup; not used for app inference
templates/
static/
```
