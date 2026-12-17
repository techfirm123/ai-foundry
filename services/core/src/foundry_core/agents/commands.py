"""Validated commands for managing agent definitions."""

from pydantic import BaseModel, ConfigDict, Field, field_validator

from foundry_core.agents.contracts import AgentModelConfig, AgentToolPolicy


class AgentCreateRequest(BaseModel):
    """Input required to create a new agent definition."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)
    instructions: str = Field(min_length=1, max_length=50_000)

    model: AgentModelConfig

    tool_policy: AgentToolPolicy = Field(
        default_factory=AgentToolPolicy,
    )

    @field_validator("name", "instructions")
    @classmethod
    def validate_non_blank_text(cls, value: str) -> str:
        """Normalize text and reject whitespace-only values."""

        normalized = value.strip()

        if not normalized:
            raise ValueError("Value cannot be empty.")

        return normalized


class AgentUpdateRequest(BaseModel):
    """Input required to update an existing agent definition."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)

    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)
    instructions: str = Field(min_length=1, max_length=50_000)

    model: AgentModelConfig

    tool_policy: AgentToolPolicy = Field(
        default_factory=AgentToolPolicy,
    )

    @field_validator("name", "instructions")
    @classmethod
    def validate_non_blank_text(cls, value: str) -> str:
        """Normalize text and reject whitespace-only values."""

        normalized = value.strip()

        if not normalized:
            raise ValueError("Value cannot be empty.")

        return normalized


class AgentVersionRequest(BaseModel):
    """Version precondition for lifecycle operations."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
