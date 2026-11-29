import sqlite3

import pytest

from database import db
from repositories import prediction_repository as repo
from services.prediction_service import DIAGNOSTIC_FEATURES


@pytest.fixture
def database_path(tmp_path):
    path = db.init_db(tmp_path / "repository.db")
    with db.transaction(path) as conn:
        conn.execute("INSERT INTO users(name,email,password,role) VALUES ('A','a@example.invalid','x','user')")
        conn.execute("INSERT INTO users(name,email,password,role) VALUES ('B','b@example.invalid','x','user')")
    return path


def sample_features():
    return {name: 1.25 for name in DIAGNOSTIC_FEATURES}


def test_create_persists_prediction_and_exactly_30_features_atomically(database_path):
    prediction = repo.create_prediction(1, "M", 0.91, sample_features(), "test:v1", db_path=database_path)
    assert prediction["id"] > 0
    assert repo.get_prediction_features(prediction["id"], 1, database_path) == sample_features()


def test_invalid_prediction_creates_no_partial_rows(database_path):
    features = sample_features()
    features.pop("area_mean")
    with pytest.raises(repo.PredictionRepositoryError, match="Exactly 30"):
        repo.create_prediction(1, "M", 0.9, features, db_path=database_path)
    assert repo.get_total_prediction_count(1, database_path) == 0


def test_owner_scoping_and_cascade_delete(database_path):
    prediction = repo.create_prediction(1, "B", 0.8, sample_features(), db_path=database_path)
    prediction_id = prediction["id"]
    assert repo.get_prediction_by_id(prediction_id, 2, database_path) is None
    assert repo.get_prediction_features(prediction_id, 2, database_path) is None
    assert repo.delete_prediction(prediction_id, 2, database_path) is False
    assert repo.delete_prediction(prediction_id, 1, database_path) is True
    assert repo.get_total_prediction_count(1, database_path) == 0
    with db.connection(database_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM prediction_features").fetchone()[0] == 0


def test_create_prediction_does_not_depend_on_post_commit_lookup(database_path, monkeypatch):
    def fail_lookup(*args, **kwargs):
        raise AssertionError("post-commit lookup must not occur")

    monkeypatch.setattr(repo, "get_prediction_by_id", fail_lookup)
    prediction = repo.create_prediction(1, "M", 0.9, sample_features(), db_path=database_path)
    assert prediction["diagnosis"] == "M"
    with db.connection(database_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM predictions WHERE user_id=1").fetchone()[0] == 1
        assert conn.execute(
            "SELECT COUNT(*) FROM prediction_features WHERE prediction_id=?", (prediction["id"],)
        ).fetchone()[0] == 30


def test_feature_insert_failure_rolls_back_prediction_and_feature_rows(database_path):
    with db.transaction(database_path) as conn:
        conn.execute(
            """CREATE TRIGGER reject_one_feature BEFORE INSERT ON prediction_features
               WHEN NEW.feature_name = 'area_mean'
               BEGIN SELECT RAISE(ABORT, 'injected feature insert failure'); END"""
        )
    with pytest.raises(sqlite3.IntegrityError, match="injected feature insert failure"):
        repo.create_prediction(1, "M", 0.9, sample_features(), db_path=database_path)
    with db.connection(database_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM predictions").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM prediction_features").fetchone()[0] == 0
