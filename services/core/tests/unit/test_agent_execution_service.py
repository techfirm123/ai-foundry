"""Tests for agent execution orchestration."""

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime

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
from foundry_core.agents.execution_service import (
    AgentDefinitionNotActiveError,
    AgentDefinitionNotFoundError,
    AgentExecutionService,
    AgentProviderNotConfiguredError,
)
from foundry_core.providers.contracts import (
    ChatCompletionRequest,
    ChatStreamEvent,
    ModelInfo,
)


class FakeAgentRepository:
    """Small in-memory agent-definition repository for service tests."""

    def __init__(self, definition: AgentDefinition | None) -> None:
        self.definition = definition

    def get(self, agent_id: str) -> AgentDefinition | None:
        if self.definition is None or self.definition.agent_id != agent_id:
            return None
        return self.definition


class FakeExecutionRepository:
    """In-memory execution store implementing the persistence contract."""

    def __init__(self) -> None:
        self.execution: AgentExecution | None = None
        self.events: list[AgentExecutionEvent] = []

    def create(self, execution: AgentExecution) -> AgentExecution:
        if self.execution is not None:
            raise ValueError("An execution has already been created.")
        self.execution = execution
        return execution

    def append_event(self, event: AgentExecutionEvent) -> AgentExecutionEvent:
        expected_sequence = len(self.events) + 1
        if event.sequence != expected_sequence:
            raise ValueError("Event sequence does not match the expected sequence.")
        self.events.append(event)
        return event

    def update_with_event(
        self,
        execution: AgentExecution,
        event: AgentExecutionEvent,
        *,
        expected_updated_at: datetime,
    ) -> AgentExecution:
        if self.execution is None:
            raise ValueError("No execution has been created.")
        if self.execution.updated_at != expected_updated_at:
            raise ValueError("Stale execution snapshot.")
        if event.sequence != len(self.events) + 1:
            raise ValueError("Unexpected event sequence.")
        self.execution = execution
        self.events.append(event)
        return execution


class FakeProvider:
    """Provider fake with controllable catalogue and stream events."""

    def __init__(
        self,
        events: list[ChatStreamEvent] | None = None,
        models: list[ModelInfo] | None = None,
    ) -> None:
        self.events = (
            events
            if events is not None
            else [
                ChatStreamEvent(event="token", content="Hello"),
                ChatStreamEvent(event="completed", model="qwen2.5:7b"),
            ]
        )
        self.models = (
            models
            if models is not None
            else [
                ModelInfo(name="qwen2.5:7b", model="qwen2.5:7b"),
            ]
        )
        self.last_request: ChatCompletionRequest | None = None

    async def list_models(self) -> list[ModelInfo]:
        return self.models

    def stream_chat(
        self,
        request: ChatCompletionRequest,
    ) -> AsyncIterator[ChatStreamEvent]:
        self.last_request = request

        async def generate() -> AsyncIterator[ChatStreamEvent]:
            for event in self.events:
                yield event

        return generate()


class BlockingProvider(FakeProvider):
    """Provider that remains active after emitting its first token."""

    def stream_chat(
        self,
        request: ChatCompletionRequest,
    ) -> AsyncIterator[ChatStreamEvent]:
        self.last_request = request

        async def generate() -> AsyncIterator[ChatStreamEvent]:
            yield ChatStreamEvent(event="token", content="Partial answer")
            await asyncio.Event().wait()

        return generate()


def _active_definition(
    *,
    status: AgentDefinitionStatus = AgentDefinitionStatus.ACTIVE,
) -> AgentDefinition:
    return AgentDefinition(
        agent_id="agent-test-001",
        name="Test agent",
        instructions="You are a helpful test agent.",
        model=AgentModelConfig(
            provider_id="ollama",
            model="qwen2.5:7b",
        ),
        status=status,
    )


def _build_service(
    provider: FakeProvider | None = None,
    *,
    definition: AgentDefinition | None = None,
) -> tuple[AgentExecutionService, FakeExecutionRepository, FakeProvider]:
    resolved_provider = provider if provider is not None else FakeProvider()
    execution_repository = FakeExecutionRepository()
    providers = {"ollama": resolved_provider}
    service = AgentExecutionService(
        FakeAgentRepository(definition or _active_definition()),
        execution_repository,
        providers,
    )
    return service, execution_repository, resolved_provider


@pytest.mark.asyncio
async def test_execute_persists_lifecycle_and_streamed_message_events() -> None:
    provider = FakeProvider(
        events=[
            ChatStreamEvent(event="token", content="Hello"),
            ChatStreamEvent(event="token", content=" world"),
            ChatStreamEvent(event="completed", model="qwen2.5:7b"),
        ]
    )
    service, repository, _ = _build_service(provider)

    emitted = [
        event
        async for event in service.execute(
            AgentRunRequest(agent_id="agent-test-001", message="Say hello.")
        )
    ]

    assert repository.execution is not None
    assert repository.execution.state == AgentExecutionState.COMPLETED
    assert repository.execution.finished_at is not None
    assert [event.sequence for event in repository.events] == list(range(1, 7))
    assert [event.event for event in emitted] == [
        AgentEventType.RUN_STARTED,
        AgentEventType.STATE_CHANGED,
        AgentEventType.STATE_CHANGED,
        AgentEventType.MESSAGE_DELTA,
        AgentEventType.MESSAGE_DELTA,
        AgentEventType.RUN_COMPLETED,
    ]
    assert [event.content for event in emitted if event.event == AgentEventType.MESSAGE_DELTA] == [
        "Hello",
        " world",
    ]
    assert provider.last_request is not None
    assert provider.last_request.model == "qwen2.5:7b"
    assert provider.last_request.messages[0].content == "You are a helpful test agent."
    assert provider.last_request.messages[1].content == "Say hello."


@pytest.mark.asyncio
async def test_execute_rejects_unknown_agent_before_creating_execution() -> None:
    service = AgentExecutionService(
        FakeAgentRepository(None),
        FakeExecutionRepository(),
        {"ollama": FakeProvider()},
    )

    with pytest.raises(AgentDefinitionNotFoundError):
        _ = [
            event
            async for event in service.execute(
                AgentRunRequest(agent_id="agent-test-001", message="Hello")
            )
        ]


@pytest.mark.asyncio
async def test_execute_rejects_inactive_agent_before_creating_execution() -> None:
    service, repository, _ = _build_service(
        definition=_active_definition(status=AgentDefinitionStatus.DRAFT)
    )

    with pytest.raises(AgentDefinitionNotActiveError):
        _ = [
            event
            async for event in service.execute(
                AgentRunRequest(agent_id="agent-test-001", message="Hello")
            )
        ]

    assert repository.execution is None


@pytest.mark.asyncio
async def test_execute_rejects_unconfigured_provider_before_creating_execution() -> None:
    repository = FakeExecutionRepository()
    service = AgentExecutionService(
        FakeAgentRepository(_active_definition()),
        repository,
        {},
    )

    with pytest.raises(AgentProviderNotConfiguredError):
        _ = [
            event
            async for event in service.execute(
                AgentRunRequest(agent_id="agent-test-001", message="Hello")
            )
        ]

    assert repository.execution is None


@pytest.mark.asyncio
async def test_missing_model_fails_execution_and_persists_failure_event() -> None:
    provider = FakeProvider(models=[])
    service, repository, _ = _build_service(provider)

    emitted = [
        event
        async for event in service.execute(
            AgentRunRequest(agent_id="agent-test-001", message="Hello")
        )
    ]

    assert repository.execution is not None
    assert repository.execution.state == AgentExecutionState.FAILED
    assert repository.execution.error is not None
    assert emitted[-1].event == AgentEventType.RUN_FAILED
    assert "not installed" in (emitted[-1].error or "")


@pytest.mark.asyncio
async def test_provider_stream_error_fails_execution() -> None:
    provider = FakeProvider(events=[ChatStreamEvent(event="error", error="Model request failed.")])
    service, repository, _ = _build_service(provider)

    emitted = [
        event
        async for event in service.execute(
            AgentRunRequest(agent_id="agent-test-001", message="Hello")
        )
    ]

    assert repository.execution is not None
    assert repository.execution.state == AgentExecutionState.FAILED
    assert repository.execution.error == "Model request failed."
    assert emitted[-1].event == AgentEventType.RUN_FAILED


@pytest.mark.asyncio
async def test_closing_stream_cancels_and_persists_execution() -> None:
    service, repository, _ = _build_service(BlockingProvider())
    stream = service.execute(AgentRunRequest(agent_id="agent-test-001", message="Hello"))

    first_event = await anext(stream)
    assert first_event.event == AgentEventType.RUN_STARTED
    await anext(stream)  # PREPARING
    await anext(stream)  # RUNNING
    message_event = await anext(stream)
    assert message_event.event == AgentEventType.MESSAGE_DELTA

    await stream.aclose()

    assert repository.execution is not None
    assert repository.execution.state == AgentExecutionState.CANCELLED
    assert repository.events[-1].event == AgentEventType.RUN_CANCELLED
