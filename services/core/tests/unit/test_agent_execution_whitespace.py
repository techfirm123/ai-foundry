"""Regression tests for whitespace-preserving agent execution events."""

import asyncio
import sqlite3
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path

import pytest

from foundry_core.agents.contracts import (
    AgentDefinition,
    AgentDefinitionStatus,
    AgentEventType,
    AgentExecution,
    AgentExecutionEvent,
    AgentExecutionState,
    AgentModelConfig,
    AgentRunRequest,
)
from foundry_core.agents.execution_repository import AgentExecutionRepositoryError
from foundry_core.agents.execution_service import AgentExecutionService
from foundry_core.providers.contracts import (
    ChatCompletionRequest,
    ChatStreamEvent,
    ModelInfo,
)
from foundry_core.storage.database import SCHEMA_MIGRATIONS, SQLiteDatabase

AGENT_ID = "agent-0123456789abcdef0123456789abcdef"
EXECUTION_ID = "execution-0123456789abcdef0123456789abcdef"
TIMESTAMP = "2026-12-17T00:00:00+00:00"


def _create_schema_v2_database(path: Path) -> None:
    """Create a representative existing v2 database with execution history."""

    connection = sqlite3.connect(path, isolation_level=None)

    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")

        for version in (1, 2):
            for statement in SCHEMA_MIGRATIONS[version]:
                connection.execute(statement)

        connection.execute("PRAGMA user_version = 2")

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
            (
                AGENT_ID,
                "Whitespace Test Agent",
                "Migration test agent",
                "Preserve all model output exactly.",
                '{"provider_id":"ollama","model":"test-model","options":{}}',
                '{"allowed_tool_ids":[],"approval_mode":"require_all"}',
                "active",
                1,
                TIMESTAMP,
                TIMESTAMP,
            ),
        )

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
            VALUES (?, ?, ?, ?, ?, ?, NULL, NULL)
            """,
            (
                EXECUTION_ID,
                AGENT_ID,
                "running",
                TIMESTAMP,
                TIMESTAMP,
                TIMESTAMP,
            ),
        )

        connection.execute(
            """
            INSERT INTO agent_execution_events (
                execution_id,
                sequence,
                event,
                state,
                occurred_at
            )
            VALUES (?, 1, 'run_started', 'queued', ?)
            """,
            (EXECUTION_ID, TIMESTAMP),
        )

        connection.commit()

    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise

    finally:
        connection.close()


def test_v2_migration_preserves_history_and_accepts_whitespace(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "foundry.sqlite3"
    _create_schema_v2_database(database_path)

    database = SQLiteDatabase(database_path)
    database.initialize()

    assert database.schema_version == 3

    with database.connection() as connection:
        existing_event = connection.execute(
            """
            SELECT event_id, execution_id, sequence, event, state
            FROM agent_execution_events
            WHERE execution_id = ?
            """,
            (EXECUTION_ID,),
        ).fetchone()

        assert existing_event is not None
        assert existing_event["event_id"] == 1
        assert existing_event["execution_id"] == EXECUTION_ID
        assert existing_event["sequence"] == 1
        assert existing_event["event"] == "run_started"
        assert existing_event["state"] == "queued"

        whitespace_chunks = (" ", "\n", "\t")

        for sequence, content in enumerate(whitespace_chunks, start=2):
            connection.execute(
                """
                INSERT INTO agent_execution_events (
                    execution_id,
                    sequence,
                    event,
                    content,
                    occurred_at
                )
                VALUES (?, ?, 'message_delta', ?, ?)
                """,
                (
                    EXECUTION_ID,
                    sequence,
                    content,
                    TIMESTAMP,
                ),
            )

        persisted_chunks = connection.execute(
            """
            SELECT content
            FROM agent_execution_events
            WHERE execution_id = ?
              AND event = 'message_delta'
            ORDER BY sequence
            """,
            (EXECUTION_ID,),
        ).fetchall()

        assert [row["content"] for row in persisted_chunks] == list(whitespace_chunks)

        # The migration must retain the append-only protections.
        whitespace_event = connection.execute(
            """
            SELECT event_id
            FROM agent_execution_events
            WHERE execution_id = ?
              AND sequence = 2
            """,
            (EXECUTION_ID,),
        ).fetchone()

        assert whitespace_event is not None
        event_id = whitespace_event["event_id"]

        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute(
                """
                UPDATE agent_execution_events
                SET content = 'changed'
                WHERE event_id = ?
                """,
                (event_id,),
            )

        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute(
                """
                DELETE FROM agent_execution_events
                WHERE event_id = ?
                """,
                (event_id,),
            )

        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []

        index_exists = connection.execute(
            """
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'index'
              AND name = 'idx_agent_execution_events_execution_sequence'
            """
        ).fetchone()[0]

        assert index_exists == 1

        trigger_count = connection.execute(
            """
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'trigger'
              AND name IN (
                  'trg_agent_execution_events_no_update',
                  'trg_agent_execution_events_no_delete'
              )
            """
        ).fetchone()[0]

        assert trigger_count == 2


def test_fresh_database_uses_schema_version_three(tmp_path: Path) -> None:
    database = SQLiteDatabase(tmp_path / "fresh.sqlite3")

    database.initialize()

    assert database.schema_version == 3


class _FakeAgentRepository:
    def __init__(self, definition: AgentDefinition) -> None:
        self.definition = definition

    def get(self, agent_id: str) -> AgentDefinition | None:
        if agent_id == self.definition.agent_id:
            return self.definition
        return None


class _FakeExecutionRepository:
    def __init__(self, *, fail_on_whitespace: bool = False) -> None:
        self.execution: AgentExecution | None = None
        self.events: list[AgentExecutionEvent] = []
        self.fail_on_whitespace = fail_on_whitespace

    def create(self, execution: AgentExecution) -> AgentExecution:
        self.execution = execution
        return execution

    def append_event(self, event: AgentExecutionEvent) -> AgentExecutionEvent:
        if (
            self.fail_on_whitespace
            and event.event == AgentEventType.MESSAGE_DELTA
            and event.content is not None
            and event.content.isspace()
        ):
            self.fail_on_whitespace = False
            raise AgentExecutionRepositoryError("Simulated event persistence constraint failure.")

        self.events.append(event)
        return event

    def update_with_event(
        self,
        execution: AgentExecution,
        *,
        event: AgentExecutionEvent,
        expected_updated_at: datetime,
    ) -> AgentExecution:
        assert self.execution is not None
        assert self.execution.updated_at == expected_updated_at

        self.execution = execution
        self.events.append(event)
        return execution


class _FakeProvider:
    async def list_models(self) -> list[ModelInfo]:
        return [
            ModelInfo(
                name="test-model",
                model="test-model",
                size=None,
                digest=None,
                modified_at=None,
                details=None,
            )
        ]

    async def stream_chat(
        self,
        request: ChatCompletionRequest,
    ) -> AsyncIterator[ChatStreamEvent]:
        assert request.model == "test-model"

        yield ChatStreamEvent(event="token", content=" ")
        yield ChatStreamEvent(event="token", content="Hello")
        yield ChatStreamEvent(event="completed")


def _build_execution_service(
    repository: _FakeExecutionRepository,
) -> AgentExecutionService:
    definition = AgentDefinition(
        agent_id=AGENT_ID,
        name="Whitespace Test Agent",
        instructions="Preserve every character in the model response.",
        model=AgentModelConfig(
            provider_id="ollama",
            model="test-model",
        ),
        status=AgentDefinitionStatus.ACTIVE,
    )

    return AgentExecutionService(
        agent_repository=_FakeAgentRepository(definition),
        execution_repository=repository,
        providers={"ollama": _FakeProvider()},
    )


def test_execution_preserves_whitespace_only_model_chunks() -> None:
    repository = _FakeExecutionRepository()
    service = _build_execution_service(repository)

    async def collect_events() -> list[AgentExecutionEvent]:
        return [
            event
            async for event in service.execute(
                AgentRunRequest(
                    agent_id=AGENT_ID,
                    message="Return a short greeting.",
                )
            )
        ]

    events = asyncio.run(collect_events())

    message_chunks = [
        event.content for event in events if event.event == AgentEventType.MESSAGE_DELTA
    ]

    assert message_chunks == [" ", "Hello"]
    assert "".join(chunk or "" for chunk in message_chunks) == " Hello"
    assert events[-1].event == AgentEventType.RUN_COMPLETED

    assert repository.execution is not None
    assert repository.execution.state == AgentExecutionState.COMPLETED


def test_repository_error_attempts_to_persist_terminal_failure() -> None:
    repository = _FakeExecutionRepository(fail_on_whitespace=True)
    service = _build_execution_service(repository)

    async def collect_events() -> list[AgentExecutionEvent]:
        return [
            event
            async for event in service.execute(
                AgentRunRequest(
                    agent_id=AGENT_ID,
                    message="Return a short greeting.",
                )
            )
        ]

    events = asyncio.run(collect_events())

    assert events[-1].event == AgentEventType.RUN_FAILED
    assert events[-1].sequence == 4
    assert "Simulated event persistence constraint failure" in (events[-1].error or "")

    assert repository.execution is not None
    assert repository.execution.state == AgentExecutionState.FAILED
    assert repository.execution.finished_at is not None
