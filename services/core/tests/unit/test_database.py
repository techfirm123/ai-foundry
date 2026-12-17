"""Tests for SQLite database initialization and migrations."""

import sqlite3

import pytest

from foundry_core.storage.database import (
    CURRENT_SCHEMA_VERSION,
    DatabaseNotInitializedError,
    SQLiteDatabase,
    UnsupportedDatabaseSchemaError,
)


def test_database_requires_initialization(tmp_path) -> None:
    database = SQLiteDatabase(tmp_path / "foundry.sqlite3")

    with pytest.raises(DatabaseNotInitializedError):
        with database.connection():
            pass


def test_database_initialization_creates_parent_directory(tmp_path) -> None:
    database_path = tmp_path / "nested" / "data" / "foundry.sqlite3"
    database = SQLiteDatabase(database_path)

    database.initialize()

    assert database_path.is_file()
    assert database.schema_version == CURRENT_SCHEMA_VERSION


def test_database_initialization_creates_agent_definition_table(tmp_path) -> None:
    database = SQLiteDatabase(tmp_path / "foundry.sqlite3")
    database.initialize()

    with database.connection() as connection:
        rows = connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            """
        ).fetchall()

    table_names = {row["name"] for row in rows}

    assert "agent_definitions" in table_names


def test_database_initialization_is_idempotent(tmp_path) -> None:
    database = SQLiteDatabase(tmp_path / "foundry.sqlite3")

    database.initialize()
    database.initialize()

    assert database.schema_version == CURRENT_SCHEMA_VERSION

    with database.connection() as connection:
        rows = connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table' AND name = 'agent_definitions'
            """
        ).fetchall()

    assert len(rows) == 1


def test_database_uses_write_ahead_logging(tmp_path) -> None:
    database = SQLiteDatabase(tmp_path / "foundry.sqlite3")
    database.initialize()

    with database.connection() as connection:
        journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]

    assert journal_mode.lower() == "wal"


def test_database_rejects_newer_schema_versions(tmp_path) -> None:
    database_path = tmp_path / "foundry.sqlite3"
    connection = sqlite3.connect(database_path)

    connection.execute("PRAGMA user_version = 999")
    connection.close()

    database = SQLiteDatabase(database_path)

    with pytest.raises(UnsupportedDatabaseSchemaError):
        database.initialize()
