# Work Log

This file tracks all work performed by the AI agent on this project.
Entries are appended chronologically and never removed.

---

## [2026-11-29] Task: Phase 4.1 — API security and reliability remediation

**Objective:** Apply focused fixes from the Phase 4 API audit without changing the frontend or starting Phase 5.

**Changes:**
- Updated shared JSON success/error responses and API-scoped after-request handling to set `Cache-Control: private, no-store`, including CSRF, 413, routing, and other error responses.
- Set Flask `MAX_CONTENT_LENGTH` to 64 KiB and mapped oversized API requests to a generic JSON 413 error.
- Added a lightweight, SQLite-backed per-user fixed-window limiter: 10 valid API prediction requests per 60 seconds by default. Quota updates use `BEGIN IMMEDIATE`, are shared by workers on the same SQLite database, and affect only `/api/v1/predict`. Added the additive `api_rate_limits` table; no package dependency was added.
- Capped API history page numbers at 10,000 and scoped analytics to a default trailing 365 days with a maximum 366-day window.
- Refactored `create_prediction` to read the inserted prediction inside the same transaction before commit. Removed its post-commit second-connection lookup while preserving atomic inserts and rollback behavior.
- Replaced pass-through metrics serialization with an allowlist and validation for finite [0,1] metrics, the optional 2x2 B/M confusion matrix, and selected evaluation dataset fields. Unexpected artifact keys and malformed nested values are omitted/rejected with safe 503 responses.
- Added tests for cache headers, oversized bodies, per-user/API-only rate limiting, pagination and analytics bounds, CSRF session binding, transactional rollback, avoiding post-commit reads, and metrics artifact filtering.
- Updated README with request/rate limits, SQLite storage and multi-host requirements, pagination/analytics limits, and response statuses.

**Verification:** `python -m pytest -q` completed with **57 passed** and six Python/third-party deprecation warnings. `git diff --check` found no whitespace errors; Git printed only LF-to-CRLF advisories. Tests use temporary SQLite databases; no real user database migration was run.

**Dependencies:** None added. The rate limiter is backed by the project’s SQLite database. Multi-host deployments must use a shared transactional database or a central rate-limit service; the documented local SQLite configuration is intended for single-host deployments.

**Limitations:** The 64 KiB request cap is a Flask-wide limit. The limiter counts validly shaped prediction attempts before inference, including attempts that later fail inference or persistence. Rate-limit guarantees assume all workers for an installation share the same SQLite database.

---

## [2026-11-29] Task: Phase 4 — Versioned REST API

**Objective:** Add a production-minded JSON API at `/api/v1/` while retaining the existing Flask web routes, session authentication, prediction/model pipeline, persistence layers, reports, and frontend.

**Implementation:**
- Added `routes/api/` with separate prediction, history, analytics, and model route modules, registered as nested Flask Blueprints under `/api/v1/`.
- Reused the existing signed Flask session, `PredictionService`, prediction repository, and SQL-backed history service. No second auth scheme or dependency was added.
- Required authentication across API endpoints. The prediction POST additionally requires a session-bound CSRF token fetched from `GET /api/v1/csrf-token`; this protects the cookie-authenticated state change.
- `POST /api/v1/predict` accepts only JSON objects with exactly 30 numeric JSON values, rejects bools, strings, null, extras, missing values, non-finite and negative measurements through strict endpoint and existing service validation, then persists via the existing repository and responds 201.
- History supports `page`, `per_page` (maximum 100), diagnosis, and ISO date filters. Detail and list responses are owner-scoped, return 404 for inaccessible IDs, and omit internal user IDs, recipient addresses, and raw measurements.
- Analytics delegates to SQL aggregations in the existing history service and converts confidence to the API's documented percentage unit.
- Metadata and evaluation endpoints read the model metadata and evaluation report artifacts at request time, expose an allowlist of relevant fields, and return safe 503 responses for unavailable or malformed artifacts.
- Added routing-time HTTP error normalization for API 404/405 responses while retaining standard web error responses elsewhere. Updated README endpoint, authentication/CSRF, pagination, example request, error, and test documentation.

**Testing:** Added API tests for prediction validation and persistence, unauthenticated and CSRF behavior, service/model/database failures, pagination and filters, empty history, owner isolation, analytics scoping and failures, metadata/metrics artifacts, and JSON 404/405 errors. All API database fixtures use temporary SQLite files.

**Verification:** Targeted API tests completed with **21 passed**. Final `python -m pytest -q` completed with **50 passed** and six deprecation warnings from Python/third-party dependencies. `git diff --check` reported no whitespace errors (only the repository's LF-to-CRLF advisory). All API tests use temporary databases. No frontend files were changed.

**Database test-safety note:** A one-off routing smoke check initially used Flask's default database path and triggered its normal additive initializer. A read-only check confirmed the newly present prediction tables had zero rows; those two empty tables were removed immediately, leaving the pre-existing account tables untouched. Subsequent and final test runs used only temporary databases.

**Limitations:** API authentication depends on the existing browser session/cookie login flow; there is no standalone API login or token system. Prediction confidence is exposed as a percentage, while underlying stored confidence and internal history-service aggregates remain the model probability scale. Model metrics describe the existing single historical WDBC evaluation and are not clinical validation.

---

## [2026-11-29] Task: Phase 3 — SQLite prediction history and analytics

**Objective:** Add SQLite-backed prediction history, feature storage, user-scoped retrieval, reports, and analytics while preserving the established Flask authentication and frontend architecture.

**Database and services:**
- Added `database/schema.sql` and `database/db.py` with SQLite connection helpers, parameterized queries, foreign keys enabled per connection, transaction rollback, and additive schema initialization.
- Existing `users` and `password_resets` tables are created only when absent; existing rows are not rewritten or deleted. Prediction rows use a restrictive user foreign key. Feature rows cascade only with their prediction.
- Added `repositories/prediction_repository.py` with atomic prediction plus exactly-30-feature insertion, input checks, owner-scoped lookups/deletes, and history counts.
- Added `services/history_service.py` with validated filters, paging, user-scoped details, and SQL-based summary/daily/monthly analytics.

**Application integration and privacy:**
- Updated `/predict` to save the model result and ordered diagnostic features only after inference succeeds, return the prediction ID in the response, and retain only that ID in the Flask session. Legacy prediction/visualization cookie payload keys are discarded.
- PDF and email routes now retrieve saved reports through authenticated user ownership checks. ReportLab PDF output and SMTP delivery remain available. No templates, CSS, or frontend files were changed.
- Patient identity fields (name, age, gender, contact, blood group) are not persisted. A valid optional recipient email is stored with a prediction to preserve the existing email action, whose current frontend does not submit an address in its request; general history and PDF data omit this address.
- No changes were made to the project's root `users.db` during tests. Every new database test uses a temporary SQLite database.

**Tests:** Added temporary-database tests for additive initialization and account/reset preservation, FK enforcement, atomic feature persistence and rollback, ownership isolation, cascading feature deletion, history filters/pagination/analytics, prediction/PDF/email routes, and continued password-reset database behavior.

**Verification:** `python -m pytest -q` completed with **27 passed** and four third-party/Python deprecation warnings. The standalone `pytest -q` launcher initially failed collection because it omitted the workspace root from `sys.path`; rerunning as `python -m pytest -q` succeeded. No frontend files were modified.

**Limitations:** SQLite stores diagnostic measurements and optional report recipient addresses locally without database encryption. This educational application is not clinically validated. A future retention/access policy should be defined before production use.

---

## [2026-11-29 14:49] Task: Verify changes and attempt to commit and push to Git

**Objective:** Commit and push the modified `README.md` and `tests/test_prediction_route.py` to `origin/main`.

**Actions Taken:**
- Ran `git status -sb` and `git stash show -p` to confirm the stash had already been popped and `README.md` and `tests/test_prediction_route.py` were modified in the working tree.
- Ran `git diff` to inspect the changes in `README.md` and `tests/test_prediction_route.py`.
- Ran `python -m pytest tests/test_prediction_route.py` (2 passed, 2 warnings).
- Attempted `git add README.md tests/test_prediction_route.py; git commit -m "chore: update README secret guidance and sanitize prediction route test inputs"`, which failed in the sandbox with `fatal: Unable to create 'D:/AI-breast-cancer-prediction/.git/index.lock': Permission denied` and was not approved to run unsandboxed.

**Result:** Partial — tests verified passing, but commit and push were not executed due to `.git/index.lock` permission restrictions in the sandbox and denied unsandboxed execution.

**Notes:** Provide the `git add`, `git commit`, and `git push` commands to the user so they can run them directly in their terminal.

---

## [2026-11-29 15:08] Task: Phase 2 — Train and evaluate a reproducible WDBC model

**Objective:** Use the supplied WDBC dataset to train and evaluate a model, create required model/evaluation artifacts, and switch application inference only after compatibility checks.

**Dataset audit:**
- Read `data/wdbc.data` and `data/wdbc.names`; left both source files unchanged.
- Confirmed 569 rows, 30 numeric diagnostic features, target labels `B` and `M` (357 and 212 rows), no missing cells, duplicate rows, duplicate IDs, or unexpected labels.
- Excluded `id` from training features to avoid using an identifier as a diagnostic signal.
- Recorded source dataset SHA-256 in `models/metadata.json` and `reports/evaluation.json`.

**Implementation:**
- Added root-level `train_model.py` using a fixed stratified 80/20 split (`random_state=42`) and a `StandardScaler` + `LogisticRegression` pipeline.
- Saved candidate estimator as `models/model.pkl`, with `models/metadata.json`, `reports/evaluation.json`, `reports/confusion_matrix.png`, and `reports/roc_curve.png`.
- Extended `services/prediction_service.py` to support both the legacy 31-column root model and the new 30-feature pipeline without changing its input contract.
- Ran the candidate through service compatibility tests, then updated `app.py` to load `models/model.pkl`.
- Updated README instructions and documented this work. Removed the `WORK_LOG.md` ignore rule and clarified that required data, model, and report artifacts must remain trackable.

**Holdout results (114 rows):** accuracy 0.9649, malignant precision 0.9750, malignant recall 0.9286, malignant F1 0.9512, malignant ROC-AUC 0.9960. Confusion matrix in `B`, `M` order: `[[71, 1], [3, 39]]`. This single historical dataset split is not clinical validation.

**Verification:** `python -m pytest -q` completed with 15 passed and 2 third-party deprecation warnings. Confirmed `models/model.pkl` is not ignored. The root-level backup model SHA-256 remains `73c97f50235a24590b2d33956304496f9e4a273508b1a0f18754e5c0ca2cbd09`; the WDBC data file hash remains `d606af411f3e5be8a317a5a8b652b425aaf0ff38ca683d5327ffff94c3695f4a`.

**Environment note:** Training and tests ran under Python 3.12.5 with scikit-learn 1.6.1. `runtime.txt` still specifies Python 3.11.0; compatibility was verified in the current environment, not under the deployment interpreter.

---

## [2026-11-29 15:10] Task: Phase 2 revision — Compare classifiers with stratified cross-validation

**Objective:** Expand the WDBC pipeline to compare Logistic Regression, Random Forest, and SVM using identical stratified CV folds, then select without using the holdout set.

**Implementation:**
- Updated `train_model.py` to validate the headerless 32-column file against `wdbc.names`, return ID separately, encode B=0/M=1, and pass only the 30 ordered diagnostic features to estimators.
- Compared all three models on five stratified folds of the 455-row training partition. Scaling is fitted inside Logistic Regression/SVM pipelines; Random Forest is trained without unnecessary scaling.
- Chose via the one-standard-error rule on malignant recall, then CV malignant F1, ROC-AUC, precision, F1 variation, and complexity. Selected Logistic Regression. The holdout set was evaluated once after selection; the chosen pipeline was then refitted on all 569 rows for deployment.
- Saved `models/model.pkl`, `models/model_metadata.json`, `reports/evaluation_report.json`, and the confusion matrix and ROC curve images. The metadata records dataset hashes, feature order, label mapping, CV/split configuration, selected model, metrics, and library versions.
- Updated `services/prediction_service.py` to accept only 30 caller-supplied features and map the model's encoded classes back to B/M. `app.py` continues to load the evaluated model from `models/model.pkl`.
- Updated README and retained the original Phase 1 tests. No HTML, CSS, or frontend layout was modified.

**CV comparison (mean across five validation folds):**
- Logistic Regression — accuracy 0.9714, malignant precision 0.9650, recall 0.9588, F1 0.9616, ROC-AUC 0.9954.
- Random Forest — accuracy 0.9626, malignant precision 0.9707, recall 0.9294, F1 0.9489, ROC-AUC 0.9881.
- SVM — accuracy 0.9692, malignant precision 0.9646, recall 0.9529, F1 0.9583, ROC-AUC 0.9948.

**Selected model holdout results (114 rows):** accuracy 0.9737, malignant precision 0.9756, malignant recall 0.9524, malignant F1 0.9639, ROC-AUC 0.9954. Confusion matrix in B/M order: `[[71, 1], [2, 40]]`. These are dataset metrics from one split, not clinical validation.

**Verification:** `python train_model.py` completed; `python -m pytest -q` completed with 17 passed and 2 third-party deprecation warnings. The root-level backup `model.pkl` remains unchanged (SHA-256 `73c97f50235a24590b2d33956304496f9e4a273508b1a0f18754e5c0ca2cbd09`). Tests ran on Python 3.12.5/scikit-learn 1.6.1; Python 3.11 deployment runtime was not directly available for testing.

---
