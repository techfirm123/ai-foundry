"""Integration tests for agent execution with SQLite persistence."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from foundry_core.agents.contracts import (
    AgentDefinition,
    AgentDefinitionStatus,
    AgentEventType,
    AgentExecutionState,
    AgentModelConfig,
    AgentRunRequest,
    utc_now,
)
from foundry_core.agents.execution_repository import SQLiteAgentExecutionRepository
from foundry_core.agents.execution_service import AgentExecutionService
from foundry_core.agents.repository import SQLiteAgentRepository
from foundry_core.providers.contracts import (
    ChatCompletionRequest,
    ChatStreamEvent,
    ModelInfo,
)
from foundry_core.storage.database import SQLiteDatabase


class IntegrationProvider:
    """Deterministic provider for exercising the real persistence layer."""

    def __init__(
        self,
        events: list[ChatStreamEvent] | None = None,
        *,
        block_after_token: bool = False,
        models: list[ModelInfo] | None = None,
    ) -> None:
        self.events = events or [
            ChatStreamEvent(event="token", content="SQLite integration works."),
            ChatStreamEvent(event="completed", model="qwen2.5:7b"),
        ]
        self.block_after_token = block_after_token
        self.models = models or [
            ModelInfo(name="qwen2.5:7b", model="qwen2.5:7b"),
        ]

    async def list_models(self) -> list[ModelInfo]:
        return self.models

    def stream_chat(
        self,
        request: ChatCompletionRequest,
    ) -> AsyncIterator[ChatStreamEvent]:
        async def generate() -> AsyncIterator[ChatStreamEvent]:
            for event in self.events:
                yield event

            if self.block_after_token:
                await asyncio.Event().wait()

        return generate()


def create_active_agent(
    repository: SQLiteAgentRepository,
) -> AgentDefinition:
    """Create an agent and activate it through repository versioning."""

    now = utc_now()

    draft = AgentDefinition(
        agent_id="agent-integration-001",
        name="SQLite integration agent",
        description="Used by execution persistence integration tests.",
        instructions="You are a test agent. Respond briefly.",
        model=AgentModelConfig(
            provider_id="ollama",
            model="qwen2.5:7b",
        ),
        status=AgentDefinitionStatus.DRAFT,
        version=1,
        created_at=now,
        updated_at=now,
    )

    repository.create(draft)

    active = draft.model_copy(
        update={
            "status": AgentDefinitionStatus.ACTIVE,
            "version": 2,
            "updated_at": utc_now(),
        }
    )

    return repository.update(active, expected_version=1)


def build_execution_service(
    database_path: Path,
    provider: IntegrationProvider | None = None,
) -> tuple[
    AgentExecutionService,
    SQLiteAgentExecutionRepository,
    IntegrationProvider,
]:
    """Build the service with real repositories and a deterministic provider."""

    database = SQLiteDatabase(database_path)
    agent_repository = SQLiteAgentRepository(database)
    execution_repository = SQLiteAgentExecutionRepository(database)

    create_active_agent(agent_repository)

    resolved_provider = provider or IntegrationProvider()

    service = AgentExecutionService(
        agent_repository=agent_repository,
        execution_repository=execution_repository,
        providers={"ollama": resolved_provider},
    )

    return service, execution_repository, resolved_provider


@pytest.mark.asyncio
async def test_execution_events_are_durable_across_database_reopen(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "foundry.sqlite3"

    service, execution_repository, _ = build_execution_service(database_path)

    emitted_events = [
        event
        async for event in service.execute(
            AgentRunRequest(
                agent_id="agent-integration-001",
                message="Verify durable execution.",
            )
        )
    ]

    assert emitted_events
    execution_id = emitted_events[0].execution_id

    persisted_execution = execution_repository.get(execution_id)

    assert persisted_execution is not None
    assert persisted_execution.state == AgentExecutionState.COMPLETED
    assert persisted_execution.started_at is not None
    assert persisted_execution.finished_at is not None

    persisted_events = execution_repository.list_events(
        execution_id,
        after_sequence=0,
        limit=100,
    )

    assert [event.sequence for event in persisted_events] == list(
        range(1, len(persisted_events) + 1)
    )

    assert [event.event for event in persisted_events] == [
        AgentEventType.RUN_STARTED,
        AgentEventType.STATE_CHANGED,
        AgentEventType.STATE_CHANGED,
        AgentEventType.MESSAGE_DELTA,
        AgentEventType.RUN_COMPLETED,
    ]

    message_events = [
        event for event in persisted_events if event.event == AgentEventType.MESSAGE_DELTA
    ]

    assert len(message_events) == 1
    assert message_events[0].content == "SQLite integration works."

    # Reopen the database using entirely new repository objects.
    reopened_database = SQLiteDatabase(database_path)
    reopened_execution_repository = SQLiteAgentExecutionRepository(reopened_database)

    reopened_execution = reopened_execution_repository.get(execution_id)
    reopened_events = reopened_execution_repository.list_events(
        execution_id,
        after_sequence=0,
        limit=100,
    )

    assert reopened_execution is not None
    assert reopened_execution.state == AgentExecutionState.COMPLETED
    assert reopened_events == persisted_events


@pytest.mark.asyncio
async def test_provider_failure_is_persisted_in_sqlite(
    tmp_path: Path,
) -> None:
    provider = IntegrationProvider(
        events=[
            ChatStreamEvent(
                event="error",
                error="Simulated provider failure.",
            )
        ]
    )

    service, execution_repository, _ = build_execution_service(
        tmp_path / "foundry.sqlite3",
        provider,
    )

    emitted_events = [
        event
        async for event in service.execute(
            AgentRunRequest(
                agent_id="agent-integration-001",
                message="Trigger a controlled failure.",
            )
        )
    ]

    execution_id = emitted_events[0].execution_id
    execution = execution_repository.get(execution_id)

    assert execution is not None
    assert execution.state == AgentExecutionState.FAILED
    assert execution.finished_at is not None
    assert execution.error == "Simulated provider failure."

    events = execution_repository.list_events(
        execution_id,
        after_sequence=0,
        limit=100,
    )

    assert events[-1].event == AgentEventType.RUN_FAILED
    assert events[-1].error == "Simulated provider failure."


@pytest.mark.asyncio
async def test_cancelled_execution_is_persisted_in_sqlite(
    tmp_path: Path,
) -> None:
    provider = IntegrationProvider(
        events=[
            ChatStreamEvent(event="token", content="Partial result."),
        ],
        block_after_token=True,
    )

    service, execution_repository, _ = build_execution_service(
        tmp_path / "foundry.sqlite3",
        provider,
    )

    stream = service.execute(
        AgentRunRequest(
            agent_id="agent-integration-001",
            message="Start a cancellable execution.",
        )
    )

    start_event = await anext(stream)
    assert start_event.event == AgentEventType.RUN_STARTED

    await anext(stream)  # PREPARING
    await anext(stream)  # RUNNING

    message_event = await anext(stream)
    assert message_event.event == AgentEventType.MESSAGE_DELTA

    await stream.aclose()

    execution = execution_repository.get(start_event.execution_id)

    assert execution is not None
    assert execution.state == AgentExecutionState.CANCELLED
    assert execution.finished_at is not None

    events = execution_repository.list_events(
        start_event.execution_id,
        after_sequence=0,
        limit=100,
    )

    assert events[-1].event == AgentEventType.RUN_CANCELLED
    assert events[-1].sequence == len(events)
