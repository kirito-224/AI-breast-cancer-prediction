"""Safe SQLite backup and restore helpers for local project databases."""

from __future__ import annotations

import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path


class DatabaseBackupError(RuntimeError):
    """Raised when a database backup or restore cannot be completed safely."""


def _verified_copy(source: Path, destination: Path) -> None:
    """Copy a consistent SQLite snapshot and verify it before publication."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        with closing(sqlite3.connect(source)) as source_conn, closing(
            sqlite3.connect(temporary)
        ) as target_conn:
            source_conn.backup(target_conn)
            result = target_conn.execute("PRAGMA integrity_check").fetchone()
            if not result or result[0] != "ok":
                raise DatabaseBackupError("SQLite integrity check failed for the copied database.")
        os.replace(temporary, destination)
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        if isinstance(exc, DatabaseBackupError):
            raise
        raise DatabaseBackupError("SQLite backup or restore failed.") from exc


def backup_database(source: str | Path, destination: str | Path) -> Path:
    """Create a consistent snapshot, atomically replacing an existing backup."""
    source_path = Path(source).expanduser().resolve()
    destination_path = Path(destination).expanduser().resolve()
    if source_path == destination_path:
        raise DatabaseBackupError("Backup source and destination must be different files.")
    if not source_path.is_file():
        raise DatabaseBackupError("Source database does not exist.")
    _verified_copy(source_path, destination_path)
    return destination_path


def restore_database(
    backup: str | Path, destination: str | Path, *, overwrite: bool = False
) -> Path:
    """Restore to a database path; existing files require explicit overwrite=True."""
    backup_path = Path(backup).expanduser().resolve()
    destination_path = Path(destination).expanduser().resolve()
    if backup_path == destination_path:
        raise DatabaseBackupError("Restore source and destination must be different files.")
    if not backup_path.is_file():
        raise DatabaseBackupError("Backup database does not exist.")
    if destination_path.exists() and not overwrite:
        raise DatabaseBackupError("Restore destination exists; choose another path or explicitly allow overwrite.")
    if overwrite and any(
        Path(f"{destination_path}{suffix}").exists() for suffix in ("-wal", "-shm")
    ):
        raise DatabaseBackupError("Close the application and clear SQLite sidecars before replacing this database.")
    _verified_copy(backup_path, destination_path)
    return destination_path
