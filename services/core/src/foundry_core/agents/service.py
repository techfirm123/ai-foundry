"""Application service for agent-definition management."""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from foundry_core.agents.commands import (
    AgentCreateRequest,
    AgentUpdateRequest,
)
from foundry_core.agents.contracts import (
    AgentDefinition,
    AgentDefinitionStatus,
)
from foundry_core.agents.repository import (
    AgentNotFoundError,
    AgentVersionConflictError,
    ArchivedAgentError,
    SQLiteAgentRepository,
)
from foundry_core.providers.contracts import ModelProvider


class AgentServiceError(RuntimeError):
    """Base error for agent-management operations."""


class AgentStateConflictError(AgentServiceError):
    """Raised when an operation is invalid for the current agent state."""


class AgentProviderNotFoundError(AgentServiceError):
    """Raised when an agent references an unregistered model provider."""


class AgentModelNotAvailableError(AgentServiceError):
    """Raised when the configured model is not currently installed."""


class AgentService:
    """Enforces agent-definition rules over persistent storage."""

    def __init__(
        self,
        repository: SQLiteAgentRepository,
        providers: Mapping[str, ModelProvider],
    ) -> None:
        self._repository = repository
        self._providers = providers

    def create(self, request: AgentCreateRequest) -> AgentDefinition:
        """Create a new draft agent definition with a generated identifier."""

        now = datetime.now(UTC)

        definition = AgentDefinition(
            agent_id=f"agent-{uuid4().hex}",
            name=request.name,
            description=request.description,
            instructions=request.instructions,
            model=request.model,
            tool_policy=request.tool_policy,
            status=AgentDefinitionStatus.DRAFT,
            version=1,
            created_at=now,
            updated_at=now,
        )

        return self._repository.create(definition)

    def get(self, agent_id: str) -> AgentDefinition:
        """Retrieve an agent or raise a not-found error."""

        definition = self._repository.get(agent_id)

        if definition is None:
            raise AgentNotFoundError(f"Agent '{agent_id}' was not found.")

        return definition

    def list(
        self,
        *,
        status: AgentDefinitionStatus | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AgentDefinition]:
        """List agent definitions."""

        return self._repository.list(
            status=status,
            limit=limit,
            offset=offset,
        )

    def update(
        self,
        agent_id: str,
        request: AgentUpdateRequest,
    ) -> AgentDefinition:
        """Update a definition using optimistic concurrency."""

        current = self.get(agent_id)

        self._ensure_expected_version(
            current,
            request.expected_version,
        )

        if current.status == AgentDefinitionStatus.ARCHIVED:
            raise ArchivedAgentError(f"Archived agent '{agent_id}' cannot be modified.")

        # Editing an active agent invalidates its previous activation.
        next_status = (
            AgentDefinitionStatus.DRAFT
            if current.status == AgentDefinitionStatus.ACTIVE
            else current.status
        )

        updated = AgentDefinition.model_validate(
            {
                **current.model_dump(),
                "name": request.name,
                "description": request.description,
                "instructions": request.instructions,
                "model": request.model,
                "tool_policy": request.tool_policy,
                "status": next_status,
                "version": current.version + 1,
                "updated_at": self._next_timestamp(current.updated_at),
            }
        )

        return self._repository.update(
            updated,
            expected_version=request.expected_version,
        )

    async def activate(
        self,
        agent_id: str,
        *,
        expected_version: int,
    ) -> AgentDefinition:
        """Validate the configured provider/model and activate a draft."""

        current = self.get(agent_id)

        self._ensure_expected_version(current, expected_version)

        if current.status != AgentDefinitionStatus.DRAFT:
            raise AgentStateConflictError(
                f"Only draft agents can be activated. Current status: '{current.status.value}'."
            )

        provider = self._providers.get(current.model.provider_id)

        if provider is None:
            raise AgentProviderNotFoundError(
                f"Provider '{current.model.provider_id}' is not registered."
            )

        available_models = await provider.list_models()

        model_available = any(
            model.model == current.model.model or model.name == current.model.model
            for model in available_models
        )

        if not model_available:
            raise AgentModelNotAvailableError(
                f"Model '{current.model.model}' is not currently installed "
                f"for provider '{current.model.provider_id}'."
            )

        activated = current.model_copy(
            update={
                "status": AgentDefinitionStatus.ACTIVE,
                "version": current.version + 1,
                "updated_at": self._next_timestamp(current.updated_at),
            }
        )

        return self._repository.update(
            activated,
            expected_version=expected_version,
        )

    def archive(
        self,
        agent_id: str,
        *,
        expected_version: int,
    ) -> AgentDefinition:
        """Archive an agent without deleting its history."""

        current = self.get(agent_id)

        self._ensure_expected_version(current, expected_version)

        if current.status == AgentDefinitionStatus.ARCHIVED:
            raise AgentStateConflictError(f"Agent '{agent_id}' is already archived.")

        archived = current.model_copy(
            update={
                "status": AgentDefinitionStatus.ARCHIVED,
                "version": current.version + 1,
                "updated_at": self._next_timestamp(current.updated_at),
            }
        )

        return self._repository.update(
            archived,
            expected_version=expected_version,
        )

    @staticmethod
    def _ensure_expected_version(
        definition: AgentDefinition,
        expected_version: int,
    ) -> None:
        """Reject operations based on stale agent definitions."""

        if definition.version != expected_version:
            raise AgentVersionConflictError(
                f"Agent '{definition.agent_id}' has changed. "
                f"Expected version {expected_version}; "
                f"current version is {definition.version}."
            )

    @staticmethod
    def _next_timestamp(previous: datetime) -> datetime:
        """Produce a monotonically increasing UTC update timestamp."""

        now = datetime.now(UTC)
        previous_utc = previous.astimezone(UTC)

        return max(
            now,
            previous_utc + timedelta(microseconds=1),
        )
