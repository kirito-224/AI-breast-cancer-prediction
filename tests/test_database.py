import sqlite3

import pytest

from database import db


def test_init_db_preserves_existing_account_and_reset_rows(tmp_path):
    path = tmp_path / "existing.db"
    db.init_db(path)
    with db.transaction(path) as conn:
        conn.execute("INSERT INTO users(name,email,password,role) VALUES ('A','a@example.invalid','hash','user')")
        conn.execute(
            "INSERT INTO password_resets(user_id,token,expires_at) VALUES (1,'token','2099-01-01 00:00:00')"
        )

    db.init_db(path)
    with db.connection(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM password_resets").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_prediction_user_foreign_key_prevents_orphaned_rows(tmp_path):
    path = db.init_db(tmp_path / "fk.db")
    with db.transaction(path) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO predictions(user_id,diagnosis,confidence) VALUES (99,'B',0.8)"
            )
