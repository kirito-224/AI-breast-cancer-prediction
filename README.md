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

The prediction form exposes all 30 measurements in the model's exact order, grouped by mean, standard error, and worst values. Inputs start blank and are required; the optional WDBC demo button loads an actual bundled dataset row rather than fabricated defaults.

## Setup

```powershell
git clone https://github.com/SOUGATA2205/Automated-Breast-Cancer-Predictor.git
cd Automated-Breast-Cancer-Predictor
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` for local use, then replace placeholders as needed. `.env` is ignored by Git; `.env.example` contains no credentials. For production-like use, set a persistent random `SECRET_KEY`, `APP_ENV=production`, `FLASK_DEBUG=false`, and `SESSION_COOKIE_SECURE=true` in the process environment. The app refuses to start in production mode without `SECRET_KEY`; local development can use an ephemeral key. Debug mode is configurable and defaults on only for the development environment. SMTP and Gemini variables are optional:

| Variable | Required | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | Deployment | Stable Flask session signing key. |
| `APP_ENV` | No | `development`, `testing`, or `production`; defaults to development. |
| `FLASK_DEBUG` | No | Explicit debug switch (`true`/`false`); defaults to development-only. |
| `APP_DATABASE_PATH` | No | SQLite database path; defaults to root `users.db`. |
| `MAIL_SENDER` | Email features | SMTP account address. |
| `MAIL_PASSWORD` | Email features | SMTP credential or app password. |
| `MAIL_SERVER` | No | SMTP host; defaults to `smtp.gmail.com`. |
| `MAIL_PORT` | No | SMTP port; defaults to `587`. |
| `MAIL_SENDER_NAME` | No | Outgoing display name. |
| `SESSION_COOKIE_SECURE` | HTTPS deployment | Set to `true` when served over HTTPS. |
| `GEMINI_API_KEY` | AI features | Private Google AI Studio key; never commit or print it. |
| `GEMINI_MODEL` | No | Allowed Gemini model name; defaults to the configured free-tier model. |

Example for a local PowerShell session:

```powershell
$env:SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
$env:MAIL_SENDER = "you@example.com"
# Provide MAIL_PASSWORD from a local secret store or hosting environment.
python app.py
```

Set a stable `SECRET_KEY` in the process environment for any persistent deployment. Keep mail and Gemini keys private; email/AI features remain unavailable when their credentials are absent. Never commit real credentials or a production secret key. Production settings are safeguards and documentation only; this project does not include a deployment system.

All HTML POST forms use Flask-WTF session-bound CSRF tokens; JSON API routes retain the existing session-bound `X-CSRF-Token` validation. Logout is a CSRF-protected POST. Session cookies are HTTP-only and `SameSite=Lax`; secure cookies default on in production mode. Login `next` redirects are restricted to local paths. API failures use generic JSON errors without stack traces or database details. API keys are read from environment configuration and are not included in responses.

### Dependency review

The direct requirements keep the existing NumPy, pandas, scikit-learn, Matplotlib, ReportLab, Google Gen AI, and dotenv stack. Flask and Werkzeug were moved to maintained security-patched release lines and Flask-WTF updated for current Flask support; Pillow was updated to a patched release. `dash`, `plotly`, `seaborn`, `email-validator`, and `gunicorn` had no imports or runtime use in this Flask application and were removed from direct requirements. Transitive dependencies remain managed by their parent packages. No broad ML framework upgrade or new infrastructure dependency was introduced.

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

The session stores the latest prediction ID only. Names, age, gender, contact number, blood group, and diagnostic measurements are not stored in the session. To preserve the existing email-report action, a valid optional report recipient address is stored with that prediction; it is excluded from history and PDF report data. Database files and credentials are excluded from version control. Tests create isolated temporary databases and do not use the local account database.

### Local database backup and restore

The helpers in `database/backup.py` use SQLite's consistent backup API (including WAL content), verify the copied database with `PRAGMA integrity_check`, and publish through a temporary file. From the project root:

```powershell
python -c "from database.backup import backup_database; backup_database('users.db', 'backups/users-before-change.db')"
python -c "from database.backup import restore_database; restore_database('backups/users-before-change.db', 'users-restored.db')"
```

Restore to a new path first, verify it, and then configure `APP_DATABASE_PATH` to use it. To replace an existing destination deliberately, stop the application, preserve that destination separately, and call `restore_database(..., overwrite=True)`. The helper never modifies the configured project database unless it is explicitly chosen as the destination. SQLite is appropriate for this single-host academic application; concurrent writes are serialized and SQLite files should not be shared across network hosts. No migration framework is used: schema initialization creates missing objects and applies guarded additive changes. Back up before schema changes and validate migrations against a temporary copy first.

## Phase 4: versioned REST API

The JSON API is mounted separately from the existing web routes under `/api/v1/`. It reuses the current signed Flask session, prediction service, repository, and history service; it does not add JWT or another account system. Sign in through the existing application login and send the session cookie with API requests. All API endpoints require authentication. Because the session uses cookies, `POST /api/v1/predict` also requires a CSRF token: first call `GET /api/v1/csrf-token` with the authenticated cookie, then send its token in `X-CSRF-Token`.

### Endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/csrf-token` | Issue/read the API CSRF token for the signed-in session. |
| `POST` | `/api/v1/predict` | Validate all 30 diagnostic features, run inference, and save a prediction. Returns HTTP 201. |
| `GET` | `/api/v1/predictions` | List the signed-in user's history. |
| `GET` | `/api/v1/predictions/{id}` | Retrieve an owned prediction summary. |
| `GET` | `/api/v1/analytics` | Retrieve user-scoped SQL aggregates. |
| `GET` | `/api/v1/model/metadata` | Read public model metadata from `models/model_metadata.json`. |
| `GET` | `/api/v1/model/metrics` | Read evaluation results from `reports/evaluation_report.json`. |

Prediction accepts JSON with exactly these feature names (all values must be finite, non-negative numbers):

```json
{"radius_mean": 14.0, "texture_mean": 20.0, "perimeter_mean": 90.0, "area_mean": 600.0, "smoothness_mean": 0.1, "compactness_mean": 0.1, "concavity_mean": 0.1, "concave_points_mean": 0.05, "symmetry_mean": 0.18, "fractal_dimension_mean": 0.06, "radius_se": 0.3, "texture_se": 1.0, "perimeter_se": 2.0, "area_se": 20.0, "smoothness_se": 0.01, "compactness_se": 0.02, "concavity_se": 0.03, "concave_points_se": 0.01, "symmetry_se": 0.02, "fractal_dimension_se": 0.003, "radius_worst": 16.0, "texture_worst": 25.0, "perimeter_worst": 105.0, "area_worst": 800.0, "smoothness_worst": 0.13, "compactness_worst": 0.2, "concavity_worst": 0.25, "concave_points_worst": 0.1, "symmetry_worst": 0.25, "fractal_dimension_worst": 0.08}
```

Example cookie and CSRF flow (the feature values above are illustrative input, not patient records):

```powershell
curl -c cookies.txt -b cookies.txt -X POST http://127.0.0.1:5000/login -d "email=YOUR_EMAIL&password=YOUR_PASSWORD"
curl -c cookies.txt -b cookies.txt http://127.0.0.1:5000/api/v1/csrf-token
curl -b cookies.txt -H "Content-Type: application/json" -H "X-CSRF-Token: TOKEN_FROM_PREVIOUS_RESPONSE" -d '{"radius_mean":14.0, "texture_mean":20.0, "perimeter_mean":90.0, "area_mean":600.0, "smoothness_mean":0.1, "compactness_mean":0.1, "concavity_mean":0.1, "concave_points_mean":0.05, "symmetry_mean":0.18, "fractal_dimension_mean":0.06, "radius_se":0.3, "texture_se":1.0, "perimeter_se":2.0, "area_se":20.0, "smoothness_se":0.01, "compactness_se":0.02, "concavity_se":0.03, "concave_points_se":0.01, "symmetry_se":0.02, "fractal_dimension_se":0.003, "radius_worst":16.0, "texture_worst":25.0, "perimeter_worst":105.0, "area_worst":800.0, "smoothness_worst":0.13, "compactness_worst":0.2, "concavity_worst":0.25, "concave_points_worst":0.1, "symmetry_worst":0.25, "fractal_dimension_worst":0.08}' http://127.0.0.1:5000/api/v1/predict
```

Prediction responses expose diagnosis `B` or `M` and confidence as a percentage converted from the service's existing 0–1 probability. They do not include submitted measurements. History pagination uses `page` (default `1`, maximum `10,000`) and `per_page` (default `20`, maximum `100`); optional filters are `diagnosis=B|M`, `date_from=YYYY-MM-DD`, and `date_to=YYYY-MM-DD`. History and analytics are always scoped to the authenticated user. API error bodies use `{"success":false,"error":{"code":"...","message":"..."}}`; typical status codes are 400 for invalid parameters, 401 for no session, 403 for a missing/invalid CSRF token, 404 for absent or unowned predictions, 413 for oversized requests, 415 for non-JSON prediction requests, 422 for invalid feature data, 429 for the prediction rate limit, and 500/503 for safe generic service/artifact failures.

API responses use `Cache-Control: private, no-store`. Flask limits request bodies to 64 KiB; the prediction endpoint needs substantially less for 30 measurements. Prediction requests are limited to 10 valid requests per authenticated user per 60-second fixed window (`API_PREDICT_RATE_LIMIT` and `API_PREDICT_RATE_WINDOW_SECONDS`). This limit applies only to `POST /api/v1/predict`, not the legacy HTML `/predict` route. The limiter uses the additive `api_rate_limits` SQLite table and serializes quota updates in a transaction, so workers sharing the same SQLite file share the limit. No Flask-Limiter dependency is used. This setup is for a single-host SQLite deployment; multi-host deployments need a shared transactional database or central rate-limit store. Analytics defaults to the most recent 365 days and rejects requested ranges over 366 days.

Run API and regression tests with:

```powershell
python -m pytest -q
```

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
routes/
  api/
    analytics.py
    history.py
    model.py
    prediction.py
    responses.py
app.py
train_model.py
services/
  api_rate_limiter.py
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
  _authenticated_nav_links.html
  assistant.html
  history.html
static/
  assistant.js
  history.js
  workspace.css
```

## Phase 5: educational AI and local RAG

Phase 5 adds two authenticated, CSRF-protected JSON endpoints under `/api/v1/ai`:

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/ai/explain/{prediction_id}` | Explain an owned prediction using a narrow, non-identifying summary. Send `{}` as the JSON body. |
| `POST` | `/api/v1/ai/ask` | Answer a general breast-health education question. Send `{"question":"How is breast cancer evaluated?"}`. |

As with other API POST requests, first obtain `/api/v1/csrf-token` and send its token in `X-CSRF-Token`. Requests are limited to 5 per authenticated user per 60-second window across both AI endpoints. The independent quota is stored in an additive `api_ai_rate_limits` SQLite table and shared by workers using the same database.

### Gemini configuration and free-tier limits

Install the dependencies and set `GEMINI_API_KEY` in local `.env` or the process environment, using a Google AI Studio project that is not connected to paid billing. `GEMINI_MODEL` defaults to the configured allowlisted model; the provider rejects models outside its explicit allowlist and never falls back to another model or enables billing. Missing configuration, timeouts, provider quota errors, and invalid model output return safe JSON errors. No Gemini requests are made by automated tests.

Google's current free-tier terms state that submitted content may be used to improve its products. Therefore the application does not send prediction IDs, account identity, email addresses, feature measurements, or stored medical records to Gemini. The explainer sends only the predicted class, stored classifier confidence explicitly labeled as model confidence, model name, selected aggregate evaluation metrics, and limitations. The question endpoint accepts short general educational questions only and rejects common identifiers, measurement key/value dumps, and personal-case wording. Do not put personal health information into an AI question. Provider requests are capped at 12,000 prompt characters and 700 output tokens, use a 12-second timeout, and set `store=False`; the free-tier product-improvement terms still apply to content submitted for generation.

### Local retrieval and safety

The local source set is `services/ai/rag/sources.json`. It contains short educational notes and source metadata for the National Cancer Institute, American Cancer Society, and WHO, with direct source URLs. Text is normalized, split into overlapping chunks, represented by local TF-IDF with latent semantic analysis (LSA), and ranked by cosine similarity in an in-process vector store. No embedding API, paid vector database, external crawl, or medical-record ingestion is used. If local retrieval has no relevant evidence, the service returns a no-evidence response without calling Gemini. The response validator enforces an exact schema and source-ID allowlist; URLs in responses come only from the local source metadata. A fixed server-controlled disclaimer and professional-evaluation guidance are included.

The AI is educational and experimental. It cannot diagnose, rule out disease, recommend treatment, or establish clinical certainty. The existing prediction service, trained model, database records, web routes, HTML, CSS, PDF, and email behavior are unchanged. The new API route is available to existing authenticated clients; no frontend changes were made.

## Phase 7: focused frontend pages

The authenticated app includes a dedicated **AI Assistant** page at `/assistant` and a **Prediction History** page at `/history`. The assistant posts general questions to the existing `/api/v1/ai/ask` endpoint using its session-bound CSRF token; responses are rendered as plain text with links to the backend-allowlisted educational sources. The page handles expired sessions, invalid questions, AI quota responses, unavailable providers, and network failures. Chat content is not retained after the page is closed.

Prediction History requests the current user's paginated records from `/api/v1/predictions` and opens each record through the existing owner-scoped `/api/v1/predictions/{id}` route. Diagnosis filters and pagination are passed to that API. The page does not request or display diagnostic measurements. Both pages use the existing account session and navigation, reuse the project's pink, teal, navy and white styles, and adapt to narrow screens without a frontend framework. The existing 30-feature prediction form and prediction service remain unchanged.
