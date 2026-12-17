"""Tests for durable agent execution persistence."""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from foundry_core.agents.contracts import (
    AgentDefinition,
    AgentEventType,
    AgentExecution,
    AgentExecutionEvent,
    AgentExecutionState,
)
from foundry_core.agents.execution_repository import (
    AgentExecutionAlreadyExistsError,
    AgentExecutionConflictError,
    AgentExecutionNotFoundError,
    AgentExecutionSequenceConflictError,
    SQLiteAgentExecutionRepository,
)
from foundry_core.agents.repository import (
    AgentNotFoundError,
    SQLiteAgentRepository,
)
from foundry_core.storage.database import (
    APPLICATION_SCHEMA,
    CURRENT_SCHEMA_VERSION,
    SQLiteDatabase,
)


def make_definition(
    agent_id: str = "agent-0123456789abcdef0123456789abcdef",
) -> AgentDefinition:
    """Create a valid agent definition for repository tests."""

    now = datetime.now(UTC)

    return AgentDefinition(
        agent_id=agent_id,
        name="Research Assistant",
        description="Execution repository test agent.",
        instructions="Research the supplied subject carefully.",
        model={
            "provider_id": "ollama",
            "model": "qwen3.5:9b",
        },
        created_at=now,
        updated_at=now,
    )


def make_execution(
    agent_id: str = "agent-0123456789abcdef0123456789abcdef",
    execution_id: str = "execution-0123456789abcdef0123456789",
    created_at: datetime | None = None,
) -> AgentExecution:
    """Create a valid initial queued execution."""

    timestamp = created_at or datetime.now(UTC)

    return AgentExecution(
        execution_id=execution_id,
        agent_id=agent_id,
        state=AgentExecutionState.QUEUED,
        created_at=timestamp,
        updated_at=timestamp,
    )


def make_event(
    execution_id: str,
    sequence: int,
    event: AgentEventType = AgentEventType.RUN_STARTED,
    **values: object,
) -> AgentExecutionEvent:
    """Create a valid execution event."""

    return AgentExecutionEvent(
        execution_id=execution_id,
        sequence=sequence,
        event=event,
        **values,
    )


def create_test_repositories(
    tmp_path: Path,
) -> tuple[
    SQLiteDatabase,
    SQLiteAgentExecutionRepository,
    AgentDefinition,
]:
    """Create an initialized database and its agent/execution repositories."""

    database = SQLiteDatabase(tmp_path / "foundry.sqlite3")
    database.initialize()

    definition = make_definition()
    agent_repository = SQLiteAgentRepository(database)
    agent_repository.create(definition)

    execution_repository = SQLiteAgentExecutionRepository(database)

    return database, execution_repository, definition


def test_new_database_applies_all_schema_migrations(tmp_path: Path) -> None:
    database = SQLiteDatabase(tmp_path / "foundry.sqlite3")

    database.initialize()

    assert database.schema_version == CURRENT_SCHEMA_VERSION

    with database.connection() as connection:
        tables = {
            row["name"]
            for row in connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            ).fetchall()
        }

        assert "agent_definitions" in tables
        assert "agent_executions" in tables
        assert "agent_execution_events" in tables


def test_schema_v1_migration_preserves_existing_agent_definitions(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "foundry.sqlite3"
    definition = make_definition()

    database_path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(database_path) as connection:
        for statement in APPLICATION_SCHEMA:
            connection.execute(statement)

        connection.execute(
            """
            INSERT INTO agent_definitions (
                agent_id,
                name,
                description,
                instructions,
                model_json,
                tool_policy_json,
                status,
                version,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            SQLiteAgentRepository._serialize_definition(definition),
        )

        connection.execute("PRAGMA user_version = 1")

    database = SQLiteDatabase(database_path)
    database.initialize()

    assert database.schema_version == 3

    agent_repository = SQLiteAgentRepository(database)

    assert agent_repository.get(definition.agent_id) == definition

    with database.connection() as connection:
        execution_table = connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name = 'agent_executions'
            """
        ).fetchone()

    assert execution_table is not None


def test_database_migrations_are_idempotent_across_restarts(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "foundry.sqlite3"

    first_database = SQLiteDatabase(database_path)
    first_database.initialize()

    second_database = SQLiteDatabase(database_path)
    second_database.initialize()

    assert first_database.schema_version == 3
    assert second_database.schema_version == 3


def test_creates_and_retrieves_execution(tmp_path: Path) -> None:
    _, repository, definition = create_test_repositories(tmp_path)
    execution = make_execution(agent_id=definition.agent_id)

    created = repository.create(execution)
    retrieved = repository.get(execution.execution_id)

    assert created == execution
    assert retrieved == execution


def test_execution_survives_repository_and_database_recreation(
    tmp_path: Path,
) -> None:
    database, repository, definition = create_test_repositories(tmp_path)
    execution = make_execution(agent_id=definition.agent_id)

    repository.create(execution)

    recreated_database = SQLiteDatabase(database.path)
    recreated_repository = SQLiteAgentExecutionRepository(recreated_database)

    assert recreated_repository.get(execution.execution_id) == execution


def test_rejects_execution_for_unknown_agent(tmp_path: Path) -> None:
    database = SQLiteDatabase(tmp_path / "foundry.sqlite3")
    database.initialize()

    repository = SQLiteAgentExecutionRepository(database)
    execution = make_execution(agent_id="agent-unknown")

    with pytest.raises(AgentNotFoundError):
        repository.create(execution)


def test_rejects_duplicate_execution_identifier(tmp_path: Path) -> None:
    _, repository, definition = create_test_repositories(tmp_path)
    execution = make_execution(agent_id=definition.agent_id)

    repository.create(execution)

    with pytest.raises(AgentExecutionAlreadyExistsError):
        repository.create(execution)


def test_list_filters_by_agent_and_state(tmp_path: Path) -> None:
    _, repository, definition = create_test_repositories(tmp_path)

    first = make_execution(
        agent_id=definition.agent_id,
        execution_id="execution-000000000000000000000001",
        created_at=datetime(2026, 12, 16, 10, 0, tzinfo=UTC),
    )

    second = make_execution(
        agent_id=definition.agent_id,
        execution_id="execution-000000000000000000000002",
        created_at=datetime(2026, 12, 16, 11, 0, tzinfo=UTC),
    )

    repository.create(first)
    repository.create(second)

    updated = AgentExecution.model_validate(
        {
            **second.model_dump(),
            "state": AgentExecutionState.PREPARING,
            "started_at": second.created_at + timedelta(seconds=1),
            "updated_at": second.created_at + timedelta(seconds=2),
        }
    )

    repository.update(updated, expected_updated_at=second.updated_at)

    all_executions = repository.list()
    queued = repository.list(state=AgentExecutionState.QUEUED)
    preparing = repository.list(
        agent_id=definition.agent_id,
        state=AgentExecutionState.PREPARING,
    )

    assert len(all_executions) == 2
    assert [item.execution_id for item in queued] == [first.execution_id]
    assert [item.execution_id for item in preparing] == [second.execution_id]


def test_execution_list_supports_pagination(tmp_path: Path) -> None:
    _, repository, definition = create_test_repositories(tmp_path)

    executions = [
        make_execution(
            agent_id=definition.agent_id,
            execution_id=f"execution-{index:032d}",
            created_at=datetime(2026, 12, 16, 10, index, tzinfo=UTC),
        )
        for index in range(1, 4)
    ]

    for execution in executions:
        repository.create(execution)

    first_page = repository.list(limit=2, offset=0)
    second_page = repository.list(limit=2, offset=2)

    assert len(first_page) == 2
    assert len(second_page) == 1


def test_update_uses_optimistic_timestamp_concurrency(
    tmp_path: Path,
) -> None:
    _, repository, definition = create_test_repositories(tmp_path)
    execution = make_execution(agent_id=definition.agent_id)

    repository.create(execution)

    updated = AgentExecution.model_validate(
        {
            **execution.model_dump(),
            "state": AgentExecutionState.PREPARING,
            "started_at": execution.created_at + timedelta(seconds=1),
            "updated_at": execution.created_at + timedelta(seconds=2),
        }
    )

    result = repository.update(
        updated,
        expected_updated_at=execution.updated_at,
    )

    assert result.state == AgentExecutionState.PREPARING
    assert result.started_at is not None


def test_update_rejects_stale_execution_snapshot(
    tmp_path: Path,
) -> None:
    _, repository, definition = create_test_repositories(tmp_path)
    execution = make_execution(agent_id=definition.agent_id)

    repository.create(execution)

    updated = AgentExecution.model_validate(
        {
            **execution.model_dump(),
            "state": AgentExecutionState.PREPARING,
            "started_at": execution.created_at + timedelta(seconds=1),
            "updated_at": execution.created_at + timedelta(seconds=2),
        }
    )

    repository.update(
        updated,
        expected_updated_at=execution.updated_at,
    )

    stale_update = AgentExecution.model_validate(
        {
            **execution.model_dump(),
            "state": AgentExecutionState.CANCELLED,
            "finished_at": execution.created_at + timedelta(seconds=3),
            "updated_at": execution.created_at + timedelta(seconds=4),
        }
    )

    with pytest.raises(AgentExecutionConflictError):
        repository.update(
            stale_update,
            expected_updated_at=execution.updated_at,
        )


def test_appends_events_in_sequence_order(tmp_path: Path) -> None:
    _, repository, definition = create_test_repositories(tmp_path)
    execution = make_execution(agent_id=definition.agent_id)

    repository.create(execution)

    first = make_event(execution.execution_id, 1, AgentEventType.RUN_STARTED)
    second = make_event(
        execution.execution_id,
        2,
        AgentEventType.MESSAGE_DELTA,
        content="Hello ",
    )

    repository.append_event(first)
    repository.append_event(second)

    events = repository.list_events(execution.execution_id)

    assert [event.sequence for event in events] == [1, 2]
    assert events[0].event == AgentEventType.RUN_STARTED
    assert events[1].content == "Hello "


def test_event_history_supports_sequence_pagination(
    tmp_path: Path,
) -> None:
    _, repository, definition = create_test_repositories(tmp_path)
    execution = make_execution(agent_id=definition.agent_id)

    repository.create(execution)

    repository.append_event(make_event(execution.execution_id, 1, AgentEventType.RUN_STARTED))
    repository.append_event(
        make_event(
            execution.execution_id,
            2,
            AgentEventType.MESSAGE_DELTA,
            content="First",
        )
    )
    repository.append_event(
        make_event(
            execution.execution_id,
            3,
            AgentEventType.MESSAGE_DELTA,
            content="Second",
        )
    )

    events = repository.list_events(
        execution.execution_id,
        after_sequence=1,
        limit=1,
    )

    assert len(events) == 1
    assert events[0].sequence == 2


def test_rejects_non_sequential_event_append(tmp_path: Path) -> None:
    _, repository, definition = create_test_repositories(tmp_path)
    execution = make_execution(agent_id=definition.agent_id)

    repository.create(execution)

    invalid_event = make_event(
        execution.execution_id,
        2,
        AgentEventType.RUN_STARTED,
    )

    with pytest.raises(AgentExecutionSequenceConflictError):
        repository.append_event(invalid_event)

    assert repository.list_events(execution.execution_id) == []


def test_update_with_event_commits_both_records_atomically(
    tmp_path: Path,
) -> None:
    _, repository, definition = create_test_repositories(tmp_path)
    execution = make_execution(agent_id=definition.agent_id)

    repository.create(execution)

    updated = AgentExecution.model_validate(
        {
            **execution.model_dump(),
            "state": AgentExecutionState.PREPARING,
            "started_at": execution.created_at + timedelta(seconds=1),
            "updated_at": execution.created_at + timedelta(seconds=2),
        }
    )

    event = make_event(
        execution.execution_id,
        1,
        AgentEventType.STATE_CHANGED,
        state=AgentExecutionState.PREPARING,
    )

    saved_execution, saved_event = repository.update_with_event(
        updated,
        expected_updated_at=execution.updated_at,
        event=event,
    )

    assert saved_execution.state == AgentExecutionState.PREPARING
    assert saved_event.sequence == 1

    retrieved = repository.get(execution.execution_id)
    history = repository.list_events(execution.execution_id)

    assert retrieved is not None
    assert retrieved.state == AgentExecutionState.PREPARING
    assert len(history) == 1
    assert history[0].state == AgentExecutionState.PREPARING


def test_update_with_event_rolls_back_when_event_sequence_is_invalid(
    tmp_path: Path,
) -> None:
    _, repository, definition = create_test_repositories(tmp_path)
    execution = make_execution(agent_id=definition.agent_id)

    repository.create(execution)

    updated = AgentExecution.model_validate(
        {
            **execution.model_dump(),
            "state": AgentExecutionState.PREPARING,
            "started_at": execution.created_at + timedelta(seconds=1),
            "updated_at": execution.created_at + timedelta(seconds=2),
        }
    )

    invalid_event = make_event(
        execution.execution_id,
        2,
        AgentEventType.STATE_CHANGED,
        state=AgentExecutionState.PREPARING,
    )

    with pytest.raises(AgentExecutionSequenceConflictError):
        repository.update_with_event(
            updated,
            expected_updated_at=execution.updated_at,
            event=invalid_event,
        )

    retrieved = repository.get(execution.execution_id)

    assert retrieved is not None
    assert retrieved.state == AgentExecutionState.QUEUED
    assert retrieved.updated_at == execution.updated_at
    assert repository.list_events(execution.execution_id) == []


def test_event_history_is_append_only_at_database_level(
    tmp_path: Path,
) -> None:
    database, repository, definition = create_test_repositories(tmp_path)
    execution = make_execution(agent_id=definition.agent_id)

    repository.create(execution)
    repository.append_event(make_event(execution.execution_id, 1, AgentEventType.RUN_STARTED))

    with database.connection() as connection:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute(
                """
                UPDATE agent_execution_events
                SET event = ?
                WHERE execution_id = ? AND sequence = 1
                """,
                (
                    AgentEventType.RUN_COMPLETED.value,
                    execution.execution_id,
                ),
            )

        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute(
                """
                DELETE FROM agent_execution_events
                WHERE execution_id = ? AND sequence = 1
                """,
                (execution.execution_id,),
            )


def test_list_events_rejects_unknown_execution(tmp_path: Path) -> None:
    _, repository, _ = create_test_repositories(tmp_path)

    with pytest.raises(AgentExecutionNotFoundError):
        repository.list_events("execution-does-not-exist")


def test_repository_validates_pagination_arguments(tmp_path: Path) -> None:
    _, repository, _ = create_test_repositories(tmp_path)

    with pytest.raises(ValueError, match="limit"):
        repository.list(limit=0)

    with pytest.raises(ValueError, match="offset"):
        repository.list(offset=-1)

    with pytest.raises(ValueError, match="after_sequence"):
        repository.list_events("execution-unknown", after_sequence=-1)

    with pytest.raises(ValueError, match="limit"):
        repository.list_events("execution-unknown", limit=0)
