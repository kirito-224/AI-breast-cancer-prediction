CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password TEXT NOT NULL,
    role TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS password_resets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    token TEXT NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users (id)
);

CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    diagnosis TEXT NOT NULL CHECK (diagnosis IN ('B', 'M')),
    confidence REAL NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    model_version TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    recipient_email TEXT CHECK (recipient_email IS NULL OR length(recipient_email) <= 254),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_predictions_user_id ON predictions (user_id);
CREATE INDEX IF NOT EXISTS idx_predictions_created_at ON predictions (created_at);
CREATE INDEX IF NOT EXISTS idx_predictions_diagnosis ON predictions (diagnosis);

CREATE TABLE IF NOT EXISTS prediction_features (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prediction_id INTEGER NOT NULL,
    feature_name TEXT NOT NULL,
    feature_value REAL NOT NULL CHECK (feature_value >= 0.0),
    FOREIGN KEY (prediction_id) REFERENCES predictions (id) ON DELETE CASCADE,
    UNIQUE (prediction_id, feature_name)
);

CREATE TABLE IF NOT EXISTS api_rate_limits (
    user_id INTEGER PRIMARY KEY,
    window_started_at INTEGER NOT NULL,
    request_count INTEGER NOT NULL CHECK (request_count >= 0),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

-- Separate AI request quotas from the prediction endpoint quota.
CREATE TABLE IF NOT EXISTS api_ai_rate_limits (
    user_id INTEGER PRIMARY KEY,
    window_started_at INTEGER NOT NULL,
    request_count INTEGER NOT NULL CHECK (request_count >= 0),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);
