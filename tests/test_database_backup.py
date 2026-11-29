import sqlite3
from contextlib import closing

import pytest

from database.backup import DatabaseBackupError, backup_database, restore_database


def _create_database(path, value):
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("BEGIN")
        conn.execute("CREATE TABLE sample (value TEXT NOT NULL)")
        conn.execute("INSERT INTO sample(value) VALUES (?)", (value,))
        conn.commit()


def test_backup_and_restore_preserve_sqlite_data(tmp_path):
    source = tmp_path / "source.db"
    backup = tmp_path / "backups" / "snapshot.db"
    restored = tmp_path / "restored.db"
    _create_database(source, "preserved account row")

    assert backup_database(source, backup) == backup.resolve()
    assert restore_database(backup, restored) == restored.resolve()
    with closing(sqlite3.connect(restored)) as conn:
        assert conn.execute("SELECT value FROM sample").fetchone()[0] == "preserved account row"
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_restore_refuses_existing_destination_unless_explicitly_allowed(tmp_path):
    backup = tmp_path / "backup.db"
    existing = tmp_path / "existing.db"
    _create_database(backup, "backup")
    _create_database(existing, "keep this data")

    with pytest.raises(DatabaseBackupError, match="destination exists"):
        restore_database(backup, existing)
    with closing(sqlite3.connect(existing)) as conn:
        assert conn.execute("SELECT value FROM sample").fetchone()[0] == "keep this data"

    restore_database(backup, existing, overwrite=True)
    with closing(sqlite3.connect(existing)) as conn:
        assert conn.execute("SELECT value FROM sample").fetchone()[0] == "backup"


def test_backup_rejects_same_or_missing_source(tmp_path):
    source = tmp_path / "source.db"
    _create_database(source, "safe")
    with pytest.raises(DatabaseBackupError, match="different files"):
        backup_database(source, source)
    with pytest.raises(DatabaseBackupError, match="does not exist"):
        backup_database(tmp_path / "missing.db", tmp_path / "backup.db")
