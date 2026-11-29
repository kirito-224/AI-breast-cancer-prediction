# Work Log

This file tracks all work performed by the AI agent on this project.
Entries are appended chronologically and never removed.

## [2026-11-29] Task: Phase 7 — Focused frontend modernization

**Objective:** Add authenticated AI Assistant and Prediction History pages while retaining the existing Flask structure, prediction form, APIs, model, and design identity.

**Changes:**
- Added `/assistant` and `/history` pages protected by the existing login decorator, plus shared authenticated navigation links for Home, New Prediction, Prediction History, AI Assistant, Profile, and Logout.
- Built a responsive educational chat experience that calls `/api/v1/ai/ask` with the existing session-bound API CSRF token, displays loading and error states for session expiry, validation failures, quota limits, provider outages, and network errors, and renders plain-text responses with safe links to returned source citations. The page includes suggested questions, an empty state, and a fixed medical disclaimer; it does not persist chat content.
- Built a private, responsive prediction history view using `/api/v1/predictions` and `/api/v1/predictions/{id}` for pagination, diagnosis filters, and lazy record details. It displays only data returned by the user-scoped API and never requests diagnostic measurements.
- Added shared page styles with small-screen layouts, accessible focus states, loading/error states, and reduced-motion handling. Kept the existing 30-input prediction form untouched.
- Added frontend page/access tests and script contract tests; existing mocked AI API and history API tests continue to cover server-side responses, CSRF, citations, filtering, pagination, and ownership.

**Verification:** `python -m pytest -q` completed with **94 passed** and eight pre-existing dependency/runtime deprecation warnings. `node --check static/assistant.js` and `node --check static/history.js` passed. `git diff --check` completed without whitespace errors. A live local browser preview was attempted but the in-app browser could not connect to the isolated local server, so visual verification is limited to rendered template checks and responsive CSS assertions.

**Limitations:** AI responses require the existing Gemini configuration and remain educational, not diagnostic. Chat content is held only in the browser page. Responsive breakpoints were verified in CSS and automated page tests; no cross-browser screenshot review was possible in the isolated browser environment.

## [2026-11-29] Task: Phase 6 — Security, database reliability, and code quality

**Objective:** Improve configuration safety, web CSRF, dependency hygiene, SQLite recoverability, tests, and documentation without changing the ML pipeline or frontend design.

**Changes:**
- Added environment-driven `APP_ENV`, `SECRET_KEY`, `FLASK_DEBUG`, and cookie security settings. Production mode now requires an explicit secret key and cannot enable Flask debug mode. Request/form parsing limits are explicit.
- Enabled Flask-WTF session-bound CSRF for all HTML POST forms. The existing API blueprint is exempt from duplicate form CSRF checks and continues to require its session-bound API token. Added hidden tokens to existing forms and the token header to the existing email-report request.
- Changed logout to a CSRF-protected POST and restricted post-login `next` redirects to safe same-site local paths.
- Added SQLite backup and restore helpers using SQLite's online backup API, integrity checks, atomic file publication, refusal to overwrite restore destinations by default, and sidecar protection for explicit replacement.
- Reviewed direct imports and updated Flask, Werkzeug, Flask-WTF, and Pillow versions; removed unused direct requirements (`dash`, `plotly`, `seaborn`, `email-validator`, and `gunicorn`).
- Added `.env.example` with placeholders, retained ignore rules for secret `.env*` files, and stopped ignoring `WORK_LOG.md` so project documentation can be included in version control.
- Updated README with configuration, web/API CSRF, dependency review, SQLite limitations, backup/restore steps, and accurate current form behavior. Added security, redirect, CSRF, request-limit, and backup/restore tests using temporary databases.

**Verification:** `python -m pytest -q` completed with **90 passed** and eight deprecation warnings from the currently installed Flask-WTF, ReportLab, Python import machinery, and Python 3.12 SQLite datetime adapter. `git diff --check` and final Git status inspection are recorded after the final verification pass. No real user database was backed up, restored, initialized, or migrated.

**Limitations:** The backup utility is a local file operation; stop the app before explicitly replacing an active database. SQLite remains a single-host store. Tests ran against the environment's already-installed Flask 2.3.3, Werkzeug 2.3.7, Flask-WTF 1.1.1, and Pillow 10.0.0; the newer requirements pins were not installed into the shared interpreter, so those exact upgraded package versions still need an isolated-environment run. No dedicated `pip-audit` scan was run. This project remains an academic demonstration and has no clinical validation or production deployment system.

## [2026-11-29] Task: Phase 5 — Generative AI and local RAG

**Objective:** Add a free-tier-only Gemini adapter, educational prediction explanations, local retrieval-augmented education, authenticated API routes, and privacy-focused tests without changing the frontend or existing model.

**Implementation:**
- Added a provider interface and official Google Gen AI SDK adapter pinned to the currently documented 3.x SDK line and `gemini-4-hydrogen` free-tier allowlist. The adapter uses structured JSON, a 12-second timeout, 12,000-character prompt cap, 700-token output cap, `store=False`, and maps missing credentials, quota errors, timeouts, and provider failures to safe errors. No paid-model fallback or billing setup is present.
- Added `.env.example`, local `.env` loading, and ignore rules that keep `.env.example` trackable while excluding secret `.env.*` files.
- Added local source ingestion/normalization, chunking, TF-IDF/LSA vectors, cosine retrieval, and an in-process vector store for reviewed educational notes attributed to NCI, ACS, and WHO. No embedding API, external crawl, or vector database is used.
- Added `/api/v1/ai/explain/{prediction_id}` and `/api/v1/ai/ask`, which inherit the existing API session auth and CSRF protections. Prediction explanation uses owner-scoped lookup and sends only predicted class, model confidence, model type, selected aggregate evaluation values, and limitations. AI endpoints have an independent additive SQLite quota of 5 requests per user per 60 seconds.
- Added strict output schema validation, source-ID allowlisting, trusted server-side source URLs, fixed medical disclaimer, safe fallback on empty retrieval, input filters, and tests with mocked providers.
- Updated README and this work log. Existing model, database records, web behavior, HTML/CSS, PDF/email, and prediction pipeline were not intentionally changed.

**Verification:** `python -m pytest -q` completed with **78 passed** and six pre-existing dependency/runtime deprecation warnings. Tests mock all Gemini interactions; no real API call was made. `git diff --check` completed successfully (Git reports only its normal LF-to-CRLF working-copy notices for existing text files).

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


## [2026-11-29 17:40] Task: Verify `.env` and Python environment setup

**Objective:** Check whether `.env` and required runtime dependencies are properly configured.

**Actions Taken:**
- Read `d:\AI-breast-cancer-prediction\.env`, `requirements.txt`, `services/ai/gemini_provider.py`, and searched Python files for environment variable usage.
- Verified `python-dotenv` is installed (`python -c "import dotenv; print('dotenv installed')"` succeeded).
- Checked `google-genai` availability (`python -c "import dotenv, google.genai"` failed with `ModuleNotFoundError: No module named 'google.genai'`).

**Result:** Partial — `.env` structure and `GEMINI_MODEL=gemini-4-hydrogen` match `FREE_TIER_MODEL` in `services/ai/gemini_provider.py`, and `.env` is ignored by `.gitignore`, but `GEMINI_API_KEY` is blank and `google-genai` is not installed in the Python environment.

**Notes:** User needs to add their `GEMINI_API_KEY` in `.env` and install `google-genai>=3.6.1,<4.0` (e.g., via `python -m pip install -r requirements.txt`).

---


## [2026-11-29 17:57] Task: Update `.gitignore` with test/coverage artifacts and local runtime ignores

**Objective:** Add test/coverage cache ignores and verify whether any other workspace files should be ignored.

**Actions Taken:**
- Audited root directory and `git status -uall` for untracked generated/local files.
- Updated `.gitignore` to add `# Test and coverage artifacts` (`.pytest_cache/`, `.coverage`, `coverage.xml`, `htmlcov/`, `.ruff_cache/`, `.mypy_cache/`), `.venv/`, and SQLite WAL/SHM files (`*.db-wal`, `*.db-shm`).
- Re-ran `git status -uall` to confirm all intended Phase 5 source/test files remain trackable.

**Result:** Success — `.gitignore` updated and verified.

---


## [2026-11-29 18:02] Task: Ensure `WORK_LOG.md` is cleanly listed in `.gitignore`

**Objective:** Add `WORK_LOG.md` to `.gitignore` and check its Git tracking status.

**Actions Taken:**
- Checked `git ls-files WORK_LOG.md`, confirming `WORK_LOG.md` is currently tracked by Git.
- Cleaned up the trailing space on `WORK_LOG.md` in `.gitignore` and added a trailing newline.

**Result:** Success — `WORK_LOG.md` is in `.gitignore`.

**Notes:** Because `WORK_LOG.md` is already tracked in Git, `git rm --cached WORK_LOG.md` is needed to untrack it while keeping the local file.

---
