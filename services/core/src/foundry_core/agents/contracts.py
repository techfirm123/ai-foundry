"""Domain contracts for agent definitions and executions."""

from datetime import UTC, datetime
from enum import StrEnum
from re import fullmatch

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from foundry_core.providers.contracts import GenerationOptions


def utc_now() -> datetime:
    """Return the current UTC timestamp."""

    return datetime.now(UTC)


class AgentDefinitionStatus(StrEnum):
    """Lifecycle status of an agent definition."""

    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class AgentExecutionState(StrEnum):
    """Lifecycle state of one agent execution."""

    QUEUED = "queued"
    PREPARING = "preparing"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentApprovalMode(StrEnum):
    """Approval requirements for an agent's permitted tools."""

    REQUIRE_ALL = "require_all"
    REQUIRE_MUTATING = "require_mutating"
    ALLOW_WITHOUT_APPROVAL = "allow_without_approval"


class AgentEventType(StrEnum):
    """Structured events emitted during an agent execution."""

    RUN_STARTED = "run_started"
    STATE_CHANGED = "state_changed"
    MESSAGE_DELTA = "message_delta"
    APPROVAL_REQUIRED = "approval_required"
    TOOL_STARTED = "tool_started"
    TOOL_COMPLETED = "tool_completed"
    RUN_COMPLETED = "run_completed"
    RUN_FAILED = "run_failed"
    RUN_CANCELLED = "run_cancelled"


class AgentModelConfig(BaseModel):
    """Model selection and generation configuration for an agent."""

    model_config = ConfigDict(extra="forbid")

    provider_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-z][a-z0-9_-]*$",
    )

    model: str = Field(min_length=1, max_length=256)

    options: GenerationOptions = Field(
        default_factory=GenerationOptions,
    )

    @field_validator("model")
    @classmethod
    def validate_model_name(cls, value: str) -> str:
        """Reject model identifiers containing only whitespace."""

        normalized = value.strip()

        if not normalized:
            raise ValueError("Model identifier cannot be empty.")

        return normalized


class AgentToolPolicy(BaseModel):
    """Explicit tool allowlist and approval policy for an agent."""

    model_config = ConfigDict(extra="forbid")

    allowed_tool_ids: list[str] = Field(
        default_factory=list,
        max_length=64,
    )

    approval_mode: AgentApprovalMode = AgentApprovalMode.REQUIRE_ALL

    @field_validator("allowed_tool_ids")
    @classmethod
    def validate_tool_ids(cls, value: list[str]) -> list[str]:
        """Validate tool identifiers and reject duplicates."""

        normalized: list[str] = []

        for tool_id in value:
            tool_id = tool_id.strip()

            if not fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}", tool_id):
                raise ValueError(f"Invalid tool identifier: {tool_id!r}")

            if tool_id in normalized:
                raise ValueError(f"Duplicate tool identifier: {tool_id!r}")

            normalized.append(tool_id)

        return normalized


class AgentDefinition(BaseModel):
    """Reusable configuration describing an AI agent."""

    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$",
    )

    name: str = Field(min_length=1, max_length=100)

    description: str = Field(default="", max_length=1000)

    instructions: str = Field(
        min_length=1,
        max_length=50_000,
    )

    model: AgentModelConfig

    tool_policy: AgentToolPolicy = Field(
        default_factory=AgentToolPolicy,
    )

    status: AgentDefinitionStatus = AgentDefinitionStatus.DRAFT

    version: int = Field(default=1, ge=1)

    created_at: datetime = Field(default_factory=utc_now)

    updated_at: datetime = Field(default_factory=utc_now)

    @field_validator("name", "instructions")
    @classmethod
    def validate_non_blank_text(cls, value: str) -> str:
        """Normalize text and reject whitespace-only values."""

        normalized = value.strip()

        if not normalized:
            raise ValueError("Value cannot be empty.")

        return normalized

    @model_validator(mode="after")
    def validate_timestamps(self) -> "AgentDefinition":
        """Ensure definition timestamps are timezone-aware and ordered."""

        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware.")

        if self.updated_at.tzinfo is None or self.updated_at.utcoffset() is None:
            raise ValueError("updated_at must be timezone-aware.")

        if self.updated_at < self.created_at:
            raise ValueError("updated_at cannot be earlier than created_at.")

        return self


class AgentRunRequest(BaseModel):
    """Input supplied by a user to start an agent execution."""

    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$",
    )

    message: str = Field(
        min_length=1,
        max_length=100_000,
    )

    conversation_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
    )

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        """Reject empty user input."""

        normalized = value.strip()

        if not normalized:
            raise ValueError("Agent input cannot be empty.")

        return normalized


class AgentExecution(BaseModel):
    """Runtime record representing one execution of an agent."""

    model_config = ConfigDict(extra="forbid")

    execution_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$",
    )

    agent_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$",
    )

    state: AgentExecutionState = AgentExecutionState.QUEUED

    created_at: datetime = Field(default_factory=utc_now)

    updated_at: datetime = Field(default_factory=utc_now)

    started_at: datetime | None = None

    finished_at: datetime | None = None

    error: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_timestamps(self) -> "AgentExecution":
        """Ensure execution timestamps and terminal state are consistent."""

        timestamps = {
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }

        for name, value in timestamps.items():
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError(f"{name} must be timezone-aware.")

        if self.updated_at < self.created_at:
            raise ValueError("updated_at cannot be earlier than created_at.")

        if self.started_at is not None and self.started_at < self.created_at:
            raise ValueError("started_at cannot be earlier than created_at.")

        if self.finished_at is not None:
            if self.finished_at < self.created_at:
                raise ValueError("finished_at cannot be earlier than created_at.")

            if self.started_at is not None and self.finished_at < self.started_at:
                raise ValueError("finished_at cannot be earlier than started_at.")

        terminal_states = {
            AgentExecutionState.COMPLETED,
            AgentExecutionState.FAILED,
            AgentExecutionState.CANCELLED,
        }

        if self.state in terminal_states and self.finished_at is None:
            raise ValueError("Terminal executions require finished_at.")

        if self.state not in terminal_states and self.finished_at is not None:
            raise ValueError("Non-terminal executions cannot have finished_at.")

        if self.state == AgentExecutionState.FAILED and not self.error:
            raise ValueError("Failed executions require an error message.")

        if self.state != AgentExecutionState.FAILED and self.error is not None:
            raise ValueError("Only failed executions can contain an error.")

        return self
        """Ensure all supplied execution timestamps are timezone-aware."""

        timestamps = {
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }

        for name, value in timestamps.items():
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError(f"{name} must be timezone-aware.")

        if self.updated_at < self.created_at:
            raise ValueError("updated_at cannot be earlier than created_at.")

        if self.started_at is not None and self.started_at < self.created_at:
            raise ValueError("started_at cannot be earlier than created_at.")

        if self.finished_at is not None:
            if self.started_at is None:
                raise ValueError("finished_at requires started_at.")

            if self.finished_at < self.started_at:
                raise ValueError("finished_at cannot be earlier than started_at.")

        return self


class AgentExecutionEvent(BaseModel):
    """Typed event emitted during agent execution."""

    model_config = ConfigDict(extra="forbid")

    execution_id: str = Field(min_length=1, max_length=64)

    sequence: int = Field(ge=1)

    event: AgentEventType

    state: AgentExecutionState | None = None

    content: str | None = Field(default=None, max_length=100_000)

    tool_id: str | None = Field(default=None, max_length=128)

    tool_call_id: str | None = Field(default=None, max_length=128)

    approval_id: str | None = Field(default=None, max_length=128)

    error: str | None = Field(default=None, max_length=2000)

    occurred_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_event_payload(self) -> "AgentExecutionEvent":
        """Validate required payload fields for specific event types."""

        if self.occurred_at.tzinfo is None or self.occurred_at.utcoffset() is None:
            raise ValueError("occurred_at must be timezone-aware.")

        if self.event == AgentEventType.MESSAGE_DELTA:
            if not self.content:
                raise ValueError("message_delta requires non-empty content.")

        if self.event in {
            AgentEventType.TOOL_STARTED,
            AgentEventType.TOOL_COMPLETED,
        }:
            if not self.tool_id or not self.tool_call_id:
                raise ValueError("Tool events require tool_id and tool_call_id.")

        if self.event == AgentEventType.APPROVAL_REQUIRED:
            if not self.tool_id or not self.tool_call_id or not self.approval_id:
                raise ValueError(
                    "approval_required requires tool_id, tool_call_id and approval_id."
                )

        if self.event == AgentEventType.STATE_CHANGED and self.state is None:
            raise ValueError("state_changed requires a state.")

        if self.event == AgentEventType.RUN_FAILED and not self.error:
            raise ValueError("run_failed requires an error message.")

        return self
