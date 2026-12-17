"""SQLite repository for durable agent executions and event history."""

import builtins
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from foundry_core.agents.contracts import (
    AgentExecution,
    AgentExecutionEvent,
    AgentExecutionState,
)
from foundry_core.agents.repository import AgentNotFoundError
from foundry_core.storage.database import SQLiteDatabase


class AgentExecutionRepositoryError(RuntimeError):
    """Base error for agent execution repository failures."""


class AgentExecutionNotFoundError(AgentExecutionRepositoryError):
    """Raised when an execution cannot be found."""


class AgentExecutionAlreadyExistsError(AgentExecutionRepositoryError):
    """Raised when an execution identifier already exists."""


class AgentExecutionConflictError(AgentExecutionRepositoryError):
    """Raised when an execution was modified concurrently."""


class AgentExecutionSequenceConflictError(AgentExecutionRepositoryError):
    """Raised when an event does not use the next expected sequence."""


class AgentExecutionIntegrityError(AgentExecutionRepositoryError):
    """Raised when a persisted execution or event cannot be reconstructed."""


@contextmanager
def _write_transaction(connection: sqlite3.Connection) -> Iterator[None]:
    """Execute a write operation in an immediate transaction."""

    connection.execute("BEGIN IMMEDIATE")

    try:
        yield
        connection.commit()
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise


class SQLiteAgentExecutionRepository:
    """Persistent repository for agent executions and their events."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self._database = database
        self._database.initialize()

    def create(self, execution: AgentExecution) -> AgentExecution:
        """Persist a new execution in its initial queued state."""

        if execution.state != AgentExecutionState.QUEUED:
            raise ValueError("New executions must start in queued state.")

        if execution.started_at is not None:
            raise ValueError("New queued executions cannot have started_at.")

        if execution.finished_at is not None or execution.error is not None:
            raise ValueError("New executions cannot contain terminal outcome fields.")

        try:
            with self._database.connection() as connection:
                with _write_transaction(connection):
                    agent = connection.execute(
                        """
                        SELECT agent_id
                        FROM agent_definitions
                        WHERE agent_id = ?
                        """,
                        (execution.agent_id,),
                    ).fetchone()

                    if agent is None:
                        raise AgentNotFoundError(f"Agent '{execution.agent_id}' was not found.")

                    connection.execute(
                        """
                        INSERT INTO agent_executions (
                            execution_id,
                            agent_id,
                            state,
                            created_at,
                            updated_at,
                            started_at,
                            finished_at,
                            error
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        self._serialize_execution(execution),
                    )

            return execution

        except AgentNotFoundError:
            raise

        except sqlite3.IntegrityError as error:
            raise AgentExecutionAlreadyExistsError(
                f"Execution '{execution.execution_id}' already exists "
                "or violates a database constraint."
            ) from error

        except sqlite3.Error as error:
            raise AgentExecutionRepositoryError(
                f"Unable to persist execution '{execution.execution_id}': {error}"
            ) from error

    def get(self, execution_id: str) -> AgentExecution | None:
        """Retrieve an execution by its stable identifier."""

        try:
            with self._database.connection() as connection:
                row = connection.execute(
                    """
                    SELECT *
                    FROM agent_executions
                    WHERE execution_id = ?
                    """,
                    (execution_id,),
                ).fetchone()

            return self._deserialize_execution(row) if row is not None else None

        except sqlite3.Error as error:
            raise AgentExecutionRepositoryError(
                f"Unable to retrieve execution '{execution_id}': {error}"
            ) from error

    def list(
        self,
        *,
        agent_id: str | None = None,
        state: AgentExecutionState | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> builtins.list[AgentExecution]:
        """List executions with optional filters and deterministic pagination."""

        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200.")

        if offset < 0:
            raise ValueError("offset cannot be negative.")

        conditions: list[str] = []
        parameters: list[str | int] = []

        if agent_id is not None:
            conditions.append("agent_id = ?")
            parameters.append(agent_id)

        if state is not None:
            conditions.append("state = ?")
            parameters.append(state.value)

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        parameters.extend((limit, offset))

        try:
            with self._database.connection() as connection:
                rows = connection.execute(
                    f"""
                    SELECT *
                    FROM agent_executions
                    {where_clause}
                    ORDER BY created_at DESC, execution_id ASC
                    LIMIT ? OFFSET ?
                    """,
                    parameters,
                ).fetchall()

            return [self._deserialize_execution(row) for row in rows]

        except sqlite3.Error as error:
            raise AgentExecutionRepositoryError(
                f"Unable to list agent executions: {error}"
            ) from error

    def update(
        self,
        execution: AgentExecution,
        *,
        expected_updated_at: datetime,
    ) -> AgentExecution:
        """Update an execution using optimistic timestamp concurrency."""

        self._validate_update_timestamp(execution, expected_updated_at)

        try:
            with self._database.connection() as connection:
                with _write_transaction(connection):
                    self._update_execution_in_transaction(
                        connection,
                        execution,
                        expected_updated_at,
                    )

            return execution

        except (AgentExecutionNotFoundError, AgentExecutionConflictError):
            raise

        except sqlite3.Error as error:
            raise AgentExecutionRepositoryError(
                f"Unable to update execution '{execution.execution_id}': {error}"
            ) from error

    def append_event(
        self,
        event: AgentExecutionEvent,
    ) -> AgentExecutionEvent:
        """Append the next event in an execution's immutable event history."""

        try:
            with self._database.connection() as connection:
                with _write_transaction(connection):
                    self._insert_event_in_transaction(connection, event)

            return event

        except (
            AgentExecutionNotFoundError,
            AgentExecutionSequenceConflictError,
        ):
            raise

        except sqlite3.Error as error:
            raise AgentExecutionRepositoryError(
                f"Unable to append event to execution '{event.execution_id}': {error}"
            ) from error

    def update_with_event(
        self,
        execution: AgentExecution,
        *,
        expected_updated_at: datetime,
        event: AgentExecutionEvent,
    ) -> tuple[AgentExecution, AgentExecutionEvent]:
        """Update an execution and append its event atomically."""

        if event.execution_id != execution.execution_id:
            raise ValueError("The event execution_id must match the updated execution.")

        self._validate_update_timestamp(execution, expected_updated_at)

        try:
            with self._database.connection() as connection:
                with _write_transaction(connection):
                    self._update_execution_in_transaction(
                        connection,
                        execution,
                        expected_updated_at,
                    )
                    self._insert_event_in_transaction(connection, event)

            return execution, event

        except (
            AgentExecutionNotFoundError,
            AgentExecutionConflictError,
            AgentExecutionSequenceConflictError,
        ):
            raise

        except sqlite3.Error as error:
            raise AgentExecutionRepositoryError(
                f"Unable to update execution '{execution.execution_id}' "
                f"and append its event: {error}"
            ) from error

    def list_events(
        self,
        execution_id: str,
        *,
        after_sequence: int = 0,
        limit: int = 500,
    ) -> builtins.list[AgentExecutionEvent]:
        """Retrieve ordered execution events after a sequence cursor."""

        if after_sequence < 0:
            raise ValueError("after_sequence cannot be negative.")

        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000.")

        try:
            with self._database.connection() as connection:
                execution = connection.execute(
                    """
                    SELECT 1
                    FROM agent_executions
                    WHERE execution_id = ?
                    """,
                    (execution_id,),
                ).fetchone()

                if execution is None:
                    raise AgentExecutionNotFoundError(f"Execution '{execution_id}' was not found.")

                rows = connection.execute(
                    """
                    SELECT *
                    FROM agent_execution_events
                    WHERE execution_id = ?
                      AND sequence > ?
                    ORDER BY sequence ASC
                    LIMIT ?
                    """,
                    (execution_id, after_sequence, limit),
                ).fetchall()

            return [self._deserialize_event(row) for row in rows]

        except AgentExecutionNotFoundError:
            raise

        except sqlite3.Error as error:
            raise AgentExecutionRepositoryError(
                f"Unable to retrieve events for execution '{execution_id}': {error}"
            ) from error

    def _update_execution_in_transaction(
        self,
        connection: sqlite3.Connection,
        execution: AgentExecution,
        expected_updated_at: datetime,
    ) -> None:
        """Update mutable execution fields inside an active transaction."""

        current = connection.execute(
            """
            SELECT agent_id, created_at, updated_at
            FROM agent_executions
            WHERE execution_id = ?
            """,
            (execution.execution_id,),
        ).fetchone()

        if current is None:
            raise AgentExecutionNotFoundError(
                f"Execution '{execution.execution_id}' was not found."
            )

        expected_timestamp = self._serialize_timestamp(expected_updated_at)

        if current["agent_id"] != execution.agent_id or current[
            "created_at"
        ] != self._serialize_timestamp(execution.created_at):
            raise AgentExecutionConflictError(
                "Execution identity and creation timestamp are immutable."
            )

        if current["updated_at"] != expected_timestamp:
            raise AgentExecutionConflictError(
                f"Execution '{execution.execution_id}' has changed since it was read."
            )

        cursor = connection.execute(
            """
            UPDATE agent_executions
            SET
                state = ?,
                updated_at = ?,
                started_at = ?,
                finished_at = ?,
                error = ?
            WHERE execution_id = ? AND updated_at = ?
            """,
            (
                execution.state.value,
                self._serialize_timestamp(execution.updated_at),
                self._serialize_timestamp(execution.started_at),
                self._serialize_timestamp(execution.finished_at),
                execution.error,
                execution.execution_id,
                expected_timestamp,
            ),
        )

        if cursor.rowcount != 1:
            raise AgentExecutionConflictError(
                f"Execution '{execution.execution_id}' was modified concurrently."
            )

    def _insert_event_in_transaction(
        self,
        connection: sqlite3.Connection,
        event: AgentExecutionEvent,
    ) -> None:
        """Validate the next sequence and append an event inside a transaction."""

        execution = connection.execute(
            """
            SELECT 1
            FROM agent_executions
            WHERE execution_id = ?
            """,
            (event.execution_id,),
        ).fetchone()

        if execution is None:
            raise AgentExecutionNotFoundError(f"Execution '{event.execution_id}' was not found.")

        row = connection.execute(
            """
            SELECT COALESCE(MAX(sequence), 0) AS last_sequence
            FROM agent_execution_events
            WHERE execution_id = ?
            """,
            (event.execution_id,),
        ).fetchone()

        expected_sequence = int(row["last_sequence"]) + 1

        if event.sequence != expected_sequence:
            raise AgentExecutionSequenceConflictError(
                f"Execution '{event.execution_id}' expects event sequence "
                f"{expected_sequence}; received {event.sequence}."
            )

        connection.execute(
            """
            INSERT INTO agent_execution_events (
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
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            self._serialize_event(event),
        )

    @staticmethod
    def _validate_update_timestamp(
        execution: AgentExecution,
        expected_updated_at: datetime,
    ) -> None:
        """Validate optimistic update timestamp arguments."""

        if expected_updated_at.tzinfo is None or expected_updated_at.utcoffset() is None:
            raise ValueError("expected_updated_at must be timezone-aware.")

        if execution.updated_at <= expected_updated_at:
            raise ValueError("Updated execution timestamp must advance.")

    @staticmethod
    def _serialize_timestamp(value: datetime | None) -> str | None:
        """Normalize timestamps to UTC ISO-8601 strings."""

        if value is None:
            return None

        return value.astimezone(UTC).isoformat()

    @classmethod
    def _serialize_execution(
        cls,
        execution: AgentExecution,
    ) -> tuple[str | None, ...]:
        """Convert an execution into SQLite column values."""

        return (
            execution.execution_id,
            execution.agent_id,
            execution.state.value,
            cls._serialize_timestamp(execution.created_at),
            cls._serialize_timestamp(execution.updated_at),
            cls._serialize_timestamp(execution.started_at),
            cls._serialize_timestamp(execution.finished_at),
            execution.error,
        )

    @classmethod
    def _serialize_event(
        cls,
        event: AgentExecutionEvent,
    ) -> tuple[str | int | None, ...]:
        """Convert an event into SQLite column values."""

        return (
            event.execution_id,
            event.sequence,
            event.event.value,
            event.state.value if event.state is not None else None,
            event.content,
            event.tool_id,
            event.tool_call_id,
            event.approval_id,
            event.error,
            cls._serialize_timestamp(event.occurred_at),
        )

    @staticmethod
    def _deserialize_execution(row: sqlite3.Row) -> AgentExecution:
        """Reconstruct and validate an execution from SQLite."""

        try:
            return AgentExecution.model_validate(
                {
                    "execution_id": row["execution_id"],
                    "agent_id": row["agent_id"],
                    "state": row["state"],
                    "created_at": datetime.fromisoformat(row["created_at"]),
                    "updated_at": datetime.fromisoformat(row["updated_at"]),
                    "started_at": (
                        datetime.fromisoformat(row["started_at"])
                        if row["started_at"] is not None
                        else None
                    ),
                    "finished_at": (
                        datetime.fromisoformat(row["finished_at"])
                        if row["finished_at"] is not None
                        else None
                    ),
                    "error": row["error"],
                }
            )

        except (KeyError, TypeError, ValueError) as error:
            raise AgentExecutionIntegrityError(
                "A persisted agent execution is invalid or corrupted."
            ) from error

    @staticmethod
    def _deserialize_event(row: sqlite3.Row) -> AgentExecutionEvent:
        """Reconstruct and validate an event from SQLite."""

        try:
            return AgentExecutionEvent.model_validate(
                {
                    "execution_id": row["execution_id"],
                    "sequence": row["sequence"],
                    "event": row["event"],
                    "state": row["state"],
                    "content": row["content"],
                    "tool_id": row["tool_id"],
                    "tool_call_id": row["tool_call_id"],
                    "approval_id": row["approval_id"],
                    "error": row["error"],
                    "occurred_at": datetime.fromisoformat(row["occurred_at"]),
                }
            )

        except (KeyError, TypeError, ValueError) as error:
            raise AgentExecutionIntegrityError(
                "A persisted agent execution event is invalid or corrupted."
            ) from error
