"""SQLite database infrastructure and schema migrations."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

CURRENT_SCHEMA_VERSION = 3

APPLICATION_SCHEMA: tuple[str, ...] = (
    """
    CREATE TABLE agent_definitions (
        agent_id TEXT PRIMARY KEY NOT NULL,
        name TEXT NOT NULL CHECK (length(trim(name)) > 0),
        description TEXT NOT NULL,
        instructions TEXT NOT NULL,
        model_json TEXT NOT NULL,
        tool_policy_json TEXT NOT NULL,
        status TEXT NOT NULL
            CHECK (status IN ('draft', 'active', 'archived')),
        version INTEGER NOT NULL CHECK (version >= 1),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX idx_agent_definitions_status_updated
    ON agent_definitions(status, updated_at DESC)
    """,
    """
    CREATE INDEX idx_agent_definitions_updated
    ON agent_definitions(updated_at DESC)
    """,
)

AGENT_EXECUTION_SCHEMA: tuple[str, ...] = (
    """
    CREATE TABLE agent_executions (
        execution_id TEXT PRIMARY KEY NOT NULL,
        agent_id TEXT NOT NULL,
        state TEXT NOT NULL CHECK (
            state IN (
                'queued',
                'preparing',
                'running',
                'awaiting_approval',
                'completed',
                'failed',
                'cancelled'
            )
        ),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        started_at TEXT,
        finished_at TEXT,
        error TEXT,

        FOREIGN KEY (agent_id)
            REFERENCES agent_definitions(agent_id)
            ON DELETE RESTRICT,

        CHECK (updated_at >= created_at),
        CHECK (started_at IS NULL OR started_at >= created_at),
        CHECK (finished_at IS NULL OR finished_at >= created_at),
        CHECK (
            started_at IS NULL
            OR finished_at IS NULL
            OR finished_at >= started_at
        ),
        CHECK (
            (
                state IN ('completed', 'failed', 'cancelled')
                AND finished_at IS NOT NULL
            )
            OR (
                state NOT IN ('completed', 'failed', 'cancelled')
                AND finished_at IS NULL
            )
        ),
        CHECK (
            (
                state = 'failed'
                AND error IS NOT NULL
                AND length(trim(error)) > 0
            )
            OR (
                state != 'failed'
                AND error IS NULL
            )
        ),
        CHECK (error IS NULL OR length(error) <= 2000)
    )
    """,
    """
    CREATE INDEX idx_agent_executions_agent_created
    ON agent_executions(agent_id, created_at DESC)
    """,
    """
    CREATE INDEX idx_agent_executions_state_updated
    ON agent_executions(state, updated_at DESC)
    """,
    """
    CREATE TABLE agent_execution_events (
        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
        execution_id TEXT NOT NULL,
        sequence INTEGER NOT NULL CHECK (sequence >= 1),
        event TEXT NOT NULL CHECK (
            event IN (
                'run_started',
                'state_changed',
                'message_delta',
                'approval_required',
                'tool_started',
                'tool_completed',
                'run_completed',
                'run_failed',
                'run_cancelled'
            )
        ),
        state TEXT CHECK (
            state IS NULL
            OR state IN (
                'queued',
                'preparing',
                'running',
                'awaiting_approval',
                'completed',
                'failed',
                'cancelled'
            )
        ),
        content TEXT,
        tool_id TEXT,
        tool_call_id TEXT,
        approval_id TEXT,
        error TEXT,
        occurred_at TEXT NOT NULL,

        FOREIGN KEY (execution_id)
            REFERENCES agent_executions(execution_id)
            ON DELETE RESTRICT,

        UNIQUE (execution_id, sequence),

        CHECK (content IS NULL OR length(content) <= 100000),
        CHECK (tool_id IS NULL OR length(tool_id) <= 128),
        CHECK (tool_call_id IS NULL OR length(tool_call_id) <= 128),
        CHECK (approval_id IS NULL OR length(approval_id) <= 128),
        CHECK (error IS NULL OR length(error) <= 2000),

        CHECK (
            event != 'message_delta'
            OR (
                content IS NOT NULL
                AND length(trim(content)) > 0
            )
        ),
        CHECK (
            event NOT IN ('tool_started', 'tool_completed')
            OR (
                tool_id IS NOT NULL
                AND length(trim(tool_id)) > 0
                AND tool_call_id IS NOT NULL
                AND length(trim(tool_call_id)) > 0
            )
        ),
        CHECK (
            event != 'approval_required'
            OR (
                tool_id IS NOT NULL
                AND length(trim(tool_id)) > 0
                AND tool_call_id IS NOT NULL
                AND length(trim(tool_call_id)) > 0
                AND approval_id IS NOT NULL
                AND length(trim(approval_id)) > 0
            )
        ),
        CHECK (event != 'state_changed' OR state IS NOT NULL),
        CHECK (
            event != 'run_failed'
            OR (
                error IS NOT NULL
                AND length(trim(error)) > 0
            )
        )
    )
    """,
    """
    CREATE INDEX idx_agent_execution_events_execution_sequence
    ON agent_execution_events(execution_id, sequence)
    """,
    """
    CREATE TRIGGER trg_agent_execution_events_no_update
    BEFORE UPDATE ON agent_execution_events
    BEGIN
        SELECT RAISE(ABORT, 'agent execution events are append-only');
    END
    """,
    """
    CREATE TRIGGER trg_agent_execution_events_no_delete
    BEFORE DELETE ON agent_execution_events
    BEGIN
        SELECT RAISE(ABORT, 'agent execution events are append-only');
    END
    """,
)

# Migration 3 rebuilds only the event table so message_delta can contain
# whitespace-only chunks emitted by model providers.
#
# SQLite cannot alter a CHECK constraint directly. The migration therefore
# recreates the table and copies every existing event, including its event_id.
AGENT_EXECUTION_EVENT_CONTENT_MIGRATION: tuple[str, ...] = (
    """
    DROP TRIGGER IF EXISTS trg_agent_execution_events_no_update
    """,
    """
    DROP TRIGGER IF EXISTS trg_agent_execution_events_no_delete
    """,
    """
    DROP INDEX IF EXISTS idx_agent_execution_events_execution_sequence
    """,
    """
    ALTER TABLE agent_execution_events
    RENAME TO agent_execution_events_v2
    """,
    """
    CREATE TABLE agent_execution_events (
        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
        execution_id TEXT NOT NULL,
        sequence INTEGER NOT NULL CHECK (sequence >= 1),
        event TEXT NOT NULL CHECK (
            event IN (
                'run_started',
                'state_changed',
                'message_delta',
                'approval_required',
                'tool_started',
                'tool_completed',
                'run_completed',
                'run_failed',
                'run_cancelled'
            )
        ),
        state TEXT CHECK (
            state IS NULL
            OR state IN (
                'queued',
                'preparing',
                'running',
                'awaiting_approval',
                'completed',
                'failed',
                'cancelled'
            )
        ),
        content TEXT,
        tool_id TEXT,
        tool_call_id TEXT,
        approval_id TEXT,
        error TEXT,
        occurred_at TEXT NOT NULL,

        FOREIGN KEY (execution_id)
            REFERENCES agent_executions(execution_id)
            ON DELETE RESTRICT,

        UNIQUE (execution_id, sequence),

        CHECK (content IS NULL OR length(content) <= 100000),
        CHECK (tool_id IS NULL OR length(tool_id) <= 128),
        CHECK (tool_call_id IS NULL OR length(tool_call_id) <= 128),
        CHECK (approval_id IS NULL OR length(approval_id) <= 128),
        CHECK (error IS NULL OR length(error) <= 2000),

        CHECK (
            event != 'message_delta'
            OR (
                content IS NOT NULL
                AND length(content) > 0
            )
        ),
        CHECK (
            event NOT IN ('tool_started', 'tool_completed')
            OR (
                tool_id IS NOT NULL
                AND length(trim(tool_id)) > 0
                AND tool_call_id IS NOT NULL
                AND length(trim(tool_call_id)) > 0
            )
        ),
        CHECK (
            event != 'approval_required'
            OR (
                tool_id IS NOT NULL
                AND length(trim(tool_id)) > 0
                AND tool_call_id IS NOT NULL
                AND length(trim(tool_call_id)) > 0
                AND approval_id IS NOT NULL
                AND length(trim(approval_id)) > 0
            )
        ),
        CHECK (event != 'state_changed' OR state IS NOT NULL),
        CHECK (
            event != 'run_failed'
            OR (
                error IS NOT NULL
                AND length(trim(error)) > 0
            )
        )
    )
    """,
    """
    INSERT INTO agent_execution_events (
        event_id,
        execution_id,
        sequence,
        event,
        state,
        content,
        tool_id,
        tool_call_id,
        approval_id,
        error,
        occurred_at
    )
    SELECT
        event_id,
        execution_id,
        sequence,
        event,
        state,
        content,
        tool_id,
        tool_call_id,
        approval_id,
        error,
        occurred_at
    FROM agent_execution_events_v2
    """,
    """
    DROP TABLE agent_execution_events_v2
    """,
    """
    CREATE INDEX idx_agent_execution_events_execution_sequence
    ON agent_execution_events(execution_id, sequence)
    """,
    """
    CREATE TRIGGER trg_agent_execution_events_no_update
    BEFORE UPDATE ON agent_execution_events
    BEGIN
        SELECT RAISE(ABORT, 'agent execution events are append-only');
    END
    """,
    """
    CREATE TRIGGER trg_agent_execution_events_no_delete
    BEFORE DELETE ON agent_execution_events
    BEGIN
        SELECT RAISE(ABORT, 'agent execution events are append-only');
    END
    """,
)

SCHEMA_MIGRATIONS: dict[int, tuple[str, ...]] = {
    1: APPLICATION_SCHEMA,
    2: AGENT_EXECUTION_SCHEMA,
    3: AGENT_EXECUTION_EVENT_CONTENT_MIGRATION,
}


class DatabaseError(RuntimeError):
    """Base error for database infrastructure failures."""


class DatabaseNotInitializedError(DatabaseError):
    """Raised when a database is used before initialization."""


class DatabaseInitializationError(DatabaseError):
    """Raised when database initialization fails."""


class UnsupportedDatabaseSchemaError(DatabaseError):
    """Raised when the database schema is newer than this Core version."""


class SQLiteDatabase:
    """Manages application-owned SQLite database connections."""

    def __init__(self, path: Path) -> None:
        self.path = path.expanduser().resolve()
        self._initialized = False

    @property
    def schema_version(self) -> int:
        """Return the current database schema version."""

        self._require_initialized()

        with self.connection() as connection:
            row = connection.execute("PRAGMA user_version").fetchone()

        if row is None:
            raise DatabaseError("Unable to read the SQLite schema version.")

        return int(row[0])

    def initialize(self) -> None:
        """Create the database and apply pending schema migrations."""

        if self._initialized:
            return

        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)

            connection = sqlite3.connect(
                self.path,
                timeout=5.0,
                isolation_level=None,
            )

            try:
                self._configure_connection(connection)

                connection.execute("PRAGMA journal_mode = WAL")
                connection.execute("PRAGMA synchronous = NORMAL")

                connection.execute("BEGIN IMMEDIATE")

                current_version = int(connection.execute("PRAGMA user_version").fetchone()[0])

                if current_version > CURRENT_SCHEMA_VERSION:
                    raise UnsupportedDatabaseSchemaError(
                        "The database was created by a newer version of AI Foundry. "
                        f"Database schema: {current_version}; "
                        f"supported schema: {CURRENT_SCHEMA_VERSION}."
                    )

                for version in range(
                    current_version + 1,
                    CURRENT_SCHEMA_VERSION + 1,
                ):
                    migration = SCHEMA_MIGRATIONS.get(version)

                    if migration is None:
                        raise DatabaseInitializationError(
                            f"Database migration {version} is not available."
                        )

                    for statement in migration:
                        connection.execute(statement)

                    connection.execute(f"PRAGMA user_version = {version}")

                connection.commit()
                self._initialized = True

            except Exception:
                if connection.in_transaction:
                    connection.rollback()
                raise

            finally:
                connection.close()

        except (UnsupportedDatabaseSchemaError, DatabaseInitializationError):
            raise

        except (OSError, sqlite3.Error) as error:
            raise DatabaseInitializationError(
                f"Unable to initialize Foundry database at {self.path}: {error}"
            ) from error

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Open a configured SQLite connection and always close it."""

        self._require_initialized()

        connection = sqlite3.connect(
            self.path,
            timeout=5.0,
            isolation_level=None,
        )

        try:
            self._configure_connection(connection)
            yield connection

        finally:
            connection.close()

    def _configure_connection(
        self,
        connection: sqlite3.Connection,
    ) -> None:
        """Apply connection-level SQLite settings."""

        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA synchronous = NORMAL")

    def _require_initialized(self) -> None:
        """Ensure callers initialize the database first."""

        if not self._initialized:
            raise DatabaseNotInitializedError("Foundry database has not been initialized.")
