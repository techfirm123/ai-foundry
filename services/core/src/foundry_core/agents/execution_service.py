"""Execution orchestration for single-turn agent runs."""

import asyncio
from collections.abc import AsyncIterator, Mapping
from datetime import datetime
from typing import Protocol
from uuid import uuid4

from foundry_core.agents.contracts import (
    AgentDefinition,
    AgentDefinitionStatus,
    AgentEventType,
    AgentExecution,
    AgentExecutionEvent,
    AgentExecutionState,
    AgentRunRequest,
)
from foundry_core.agents.execution_repository import AgentExecutionRepositoryError
from foundry_core.agents.lifecycle import TERMINAL_STATES, transition_execution
from foundry_core.providers.contracts import (
    ChatCompletionRequest,
    ChatMessage,
    ModelProvider,
)

MAX_EVENT_CONTENT_LENGTH = 100_000


class AgentDefinitionReader(Protocol):
    """Read-only dependency required by the execution service."""

    def get(self, agent_id: str) -> AgentDefinition | None:
        """Return a definition by ID, or None when it does not exist."""
        ...


class AgentExecutionStore(Protocol):
    """Persistence operations required by one execution."""

    def create(self, execution: AgentExecution) -> object:
        """Persist a new queued execution."""
        ...

    def append_event(self, event: AgentExecutionEvent) -> object:
        """Append an event using its sequence field."""
        ...

    def update_with_event(
        self,
        execution: AgentExecution,
        *,
        event: AgentExecutionEvent,
        expected_updated_at: datetime,
    ) -> object:
        """Atomically update an execution and append its lifecycle event."""
        ...


class AgentExecutionServiceError(RuntimeError):
    """Base error for requests that cannot start an agent execution."""


class AgentDefinitionNotFoundError(AgentExecutionServiceError):
    """Raised when the requested agent definition does not exist."""


class AgentDefinitionNotActiveError(AgentExecutionServiceError):
    """Raised when an agent definition is not active."""


class AgentProviderNotConfiguredError(AgentExecutionServiceError):
    """Raised when an agent's configured provider is unavailable to Core."""


class AgentProviderStreamError(RuntimeError):
    """Raised when a provider terminates a stream with an error event."""


class AgentExecutionService:
    """Execute an active agent and persist its lifecycle and output events.

    This first execution slice deliberately supports one user message and one
    model response. Tool invocation, approval handling, conversation history,
    and background task management are separate capabilities.
    """

    def __init__(
        self,
        agent_repository: AgentDefinitionReader,
        execution_repository: AgentExecutionStore,
        providers: Mapping[str, ModelProvider],
    ) -> None:
        self._agent_repository = agent_repository
        self._execution_repository = execution_repository
        self._providers = providers

    async def execute(
        self,
        request: AgentRunRequest,
    ) -> AsyncIterator[AgentExecutionEvent]:
        """Run an agent and yield each event after it has been persisted."""

        definition = self._get_active_definition(request.agent_id)
        provider = self._get_provider(definition)

        execution = AgentExecution(
            execution_id=f"execution-{uuid4().hex}",
            agent_id=definition.agent_id,
        )
        self._execution_repository.create(execution)

        sequence = 1

        try:
            started_event = AgentExecutionEvent(
                execution_id=execution.execution_id,
                sequence=sequence,
                event=AgentEventType.RUN_STARTED,
                state=AgentExecutionState.QUEUED,
            )
            self._append_event(started_event)
            sequence += 1
            yield started_event

            execution, state_event, sequence = self._transition(
                execution,
                AgentExecutionState.PREPARING,
                AgentEventType.STATE_CHANGED,
                sequence,
            )
            yield state_event

            try:
                installed_models = await provider.list_models()
            except Exception as error:
                failed_event, execution = self._fail(
                    execution,
                    sequence,
                    self._error_message(error),
                )
                yield failed_event
                return

            selected_model = definition.model.model

            if not any(
                model.model == selected_model or model.name == selected_model
                for model in installed_models
            ):
                failed_event, execution = self._fail(
                    execution,
                    sequence,
                    f"Configured model '{selected_model}' is not installed for provider "
                    f"'{definition.model.provider_id}'.",
                )
                yield failed_event
                return

            execution, state_event, sequence = self._transition(
                execution,
                AgentExecutionState.RUNNING,
                AgentEventType.STATE_CHANGED,
                sequence,
            )
            yield state_event

            completion_received = False
            completion_request = self._build_completion_request(definition, request)

            try:
                async for provider_event in provider.stream_chat(completion_request):
                    if provider_event.event == "token":
                        # Empty chunks carry no response content. Whitespace-only
                        # chunks are valid model output and must be preserved.
                        if not provider_event.content:
                            continue

                        for content_chunk in self._split_content(provider_event.content):
                            message_event = AgentExecutionEvent(
                                execution_id=execution.execution_id,
                                sequence=sequence,
                                event=AgentEventType.MESSAGE_DELTA,
                                content=content_chunk,
                            )

                            self._append_event(message_event)
                            sequence += 1
                            yield message_event

                    elif provider_event.event == "completed":
                        completion_received = True
                        break

                    elif provider_event.event == "error":
                        raise AgentProviderStreamError(
                            provider_event.error or "The model provider reported an error."
                        )

                if not completion_received:
                    raise AgentProviderStreamError(
                        "The model provider ended the stream without a completion event."
                    )

            except AgentExecutionRepositoryError:
                raise

            except (asyncio.CancelledError, GeneratorExit):
                raise

            except Exception as error:
                failed_event, execution = self._fail(
                    execution,
                    sequence,
                    self._error_message(error),
                )
                yield failed_event
                return

            # Keep the updated execution so disconnect handling can recognize
            # that completion was already persisted.
            execution, completed_event, sequence = self._transition(
                execution,
                AgentExecutionState.COMPLETED,
                AgentEventType.RUN_COMPLETED,
                sequence,
            )
            yield completed_event

        except AgentExecutionRepositoryError as error:
            # A repository error must not silently leave a non-terminal
            # execution behind when the database can still accept a failure
            # transition. The failed event uses the current sequence because
            # the failed write was not committed.
            if execution.state not in TERMINAL_STATES:
                try:
                    failed_event, execution = self._fail(
                        execution,
                        sequence,
                        self._error_message(error),
                    )
                except Exception as recovery_error:
                    # Preserve the original persistence error. The recovery
                    # failure is retained as its cause.
                    raise error from recovery_error

                yield failed_event

        except (asyncio.CancelledError, GeneratorExit):
            if execution.state not in TERMINAL_STATES:
                self._transition(
                    execution,
                    AgentExecutionState.CANCELLED,
                    AgentEventType.RUN_CANCELLED,
                    sequence,
                )
            raise

    def _get_active_definition(self, agent_id: str) -> AgentDefinition:
        definition = self._agent_repository.get(agent_id)

        if definition is None:
            raise AgentDefinitionNotFoundError(f"Agent '{agent_id}' was not found.")

        if definition.status != AgentDefinitionStatus.ACTIVE:
            raise AgentDefinitionNotActiveError(
                f"Agent '{agent_id}' must be active before it can be executed."
            )

        return definition

    def _get_provider(self, definition: AgentDefinition) -> ModelProvider:
        provider = self._providers.get(definition.model.provider_id)

        if provider is None:
            raise AgentProviderNotConfiguredError(
                f"Provider '{definition.model.provider_id}' is not configured."
            )

        return provider

    @staticmethod
    def _build_completion_request(
        definition: AgentDefinition,
        request: AgentRunRequest,
    ) -> ChatCompletionRequest:
        return ChatCompletionRequest(
            model=definition.model.model,
            messages=[
                ChatMessage(role="system", content=definition.instructions),
                ChatMessage(role="user", content=request.message),
            ],
            options=definition.model.options,
        )

    def _append_event(self, event: AgentExecutionEvent) -> None:
        """Append an event using the sequence embedded in the event."""

        self._execution_repository.append_event(event)

    def _transition(
        self,
        execution: AgentExecution,
        target_state: AgentExecutionState,
        event_type: AgentEventType,
        sequence: int,
        *,
        error: str | None = None,
    ) -> tuple[AgentExecution, AgentExecutionEvent, int]:
        updated_execution = transition_execution(
            execution,
            target_state,
            error=error,
        )

        event = AgentExecutionEvent(
            execution_id=execution.execution_id,
            sequence=sequence,
            event=event_type,
            state=target_state,
            error=error,
        )

        self._execution_repository.update_with_event(
            updated_execution,
            event=event,
            expected_updated_at=execution.updated_at,
        )

        return updated_execution, event, sequence + 1

    def _fail(
        self,
        execution: AgentExecution,
        sequence: int,
        error: str,
    ) -> tuple[AgentExecutionEvent, AgentExecution]:
        updated_execution, event, _ = self._transition(
            execution,
            AgentExecutionState.FAILED,
            AgentEventType.RUN_FAILED,
            sequence,
            error=error,
        )

        return event, updated_execution

    @staticmethod
    def _error_message(error: Exception) -> str:
        message = str(error).strip()
        return (message or "The agent execution failed.")[:2000]

    @staticmethod
    def _split_content(content: str) -> list[str]:
        """Split large output while preserving every character."""

        return [
            content[index : index + MAX_EVENT_CONTENT_LENGTH]
            for index in range(0, len(content), MAX_EVENT_CONTENT_LENGTH)
        ]
