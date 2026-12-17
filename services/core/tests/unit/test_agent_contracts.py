"""Tests for agent domain contracts."""

import pytest
from pydantic import ValidationError

from foundry_core.agents.contracts import (
    AgentApprovalMode,
    AgentDefinition,
    AgentDefinitionStatus,
    AgentEventType,
    AgentExecutionEvent,
    AgentModelConfig,
    AgentRunRequest,
    AgentToolPolicy,
)


def _create_agent(**overrides: object) -> AgentDefinition:
    values: dict[str, object] = {
        "agent_id": "research-specialist",
        "name": "Research Specialist",
        "description": "Performs focused research tasks.",
        "instructions": "Research carefully and provide evidence-based answers.",
        "model": {
            "provider_id": "ollama",
            "model": "qwen3.5:9b",
        },
    }

    values.update(overrides)

    return AgentDefinition.model_validate(values)


def test_agent_definition_uses_safe_defaults() -> None:
    agent = _create_agent()

    assert agent.status == AgentDefinitionStatus.DRAFT
    assert agent.version == 1
    assert agent.tool_policy.allowed_tool_ids == []
    assert agent.tool_policy.approval_mode == AgentApprovalMode.REQUIRE_ALL
    assert agent.model.provider_id == "ollama"
    assert agent.model.model == "qwen3.5:9b"
    assert agent.model.options.temperature == 0.7


def test_agent_definition_normalizes_name_and_instructions() -> None:
    agent = _create_agent(
        name="  Research Specialist  ",
        instructions="  Research carefully.  ",
    )

    assert agent.name == "Research Specialist"
    assert agent.instructions == "Research carefully."


def test_agent_definition_rejects_blank_name() -> None:
    with pytest.raises(ValidationError):
        _create_agent(name="   ")


def test_agent_definition_rejects_blank_instructions() -> None:
    with pytest.raises(ValidationError):
        _create_agent(instructions="   ")


def test_agent_definition_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        _create_agent(unexpected_field="not allowed")


def test_agent_model_config_rejects_invalid_provider_id() -> None:
    with pytest.raises(ValidationError):
        AgentModelConfig(
            provider_id="Invalid Provider",
            model="qwen3.5:9b",
        )


def test_agent_tool_policy_defaults_to_empty_allowlist() -> None:
    policy = AgentToolPolicy()

    assert policy.allowed_tool_ids == []
    assert policy.approval_mode == AgentApprovalMode.REQUIRE_ALL


def test_agent_tool_policy_rejects_duplicate_tools() -> None:
    with pytest.raises(ValidationError, match="Duplicate tool identifier"):
        AgentToolPolicy(
            allowed_tool_ids=["filesystem.read", "filesystem.read"],
        )


def test_agent_tool_policy_rejects_invalid_tool_id() -> None:
    with pytest.raises(ValidationError):
        AgentToolPolicy(
            allowed_tool_ids=["../shell"],
        )


def test_agent_tool_policy_accepts_explicit_tools() -> None:
    policy = AgentToolPolicy(
        allowed_tool_ids=[
            "filesystem.read",
            "search.web",
        ],
        approval_mode=AgentApprovalMode.REQUIRE_MUTATING,
    )

    assert policy.allowed_tool_ids == [
        "filesystem.read",
        "search.web",
    ]
    assert policy.approval_mode == AgentApprovalMode.REQUIRE_MUTATING


def test_agent_run_request_normalizes_user_input() -> None:
    request = AgentRunRequest(
        agent_id="research-specialist",
        message="  Research local AI models.  ",
    )

    assert request.message == "Research local AI models."
    assert request.conversation_id is None


def test_agent_run_request_rejects_empty_input() -> None:
    with pytest.raises(ValidationError):
        AgentRunRequest(
            agent_id="research-specialist",
            message="   ",
        )


def test_message_delta_event_requires_content() -> None:
    with pytest.raises(ValidationError, match="message_delta requires"):
        AgentExecutionEvent(
            execution_id="execution-001",
            sequence=1,
            event=AgentEventType.MESSAGE_DELTA,
        )


def test_tool_event_requires_identifiers() -> None:
    with pytest.raises(ValidationError, match="tool_id and tool_call_id"):
        AgentExecutionEvent(
            execution_id="execution-001",
            sequence=1,
            event=AgentEventType.TOOL_STARTED,
        )


def test_approval_event_requires_approval_identifiers() -> None:
    with pytest.raises(ValidationError, match="approval_required requires"):
        AgentExecutionEvent(
            execution_id="execution-001",
            sequence=1,
            event=AgentEventType.APPROVAL_REQUIRED,
            tool_id="filesystem.write",
            tool_call_id="call-001",
        )


def test_state_changed_event_requires_state() -> None:
    with pytest.raises(ValidationError, match="state_changed requires"):
        AgentExecutionEvent(
            execution_id="execution-001",
            sequence=1,
            event=AgentEventType.STATE_CHANGED,
        )


def test_failed_event_requires_error_message() -> None:
    with pytest.raises(ValidationError, match="run_failed requires"):
        AgentExecutionEvent(
            execution_id="execution-001",
            sequence=1,
            event=AgentEventType.RUN_FAILED,
        )


def test_valid_message_delta_event() -> None:
    event = AgentExecutionEvent(
        execution_id="execution-001",
        sequence=1,
        event=AgentEventType.MESSAGE_DELTA,
        content="The first part of the response.",
    )

    assert event.event == AgentEventType.MESSAGE_DELTA
    assert event.content == "The first part of the response."


def test_valid_tool_started_event() -> None:
    event = AgentExecutionEvent(
        execution_id="execution-001",
        sequence=2,
        event=AgentEventType.TOOL_STARTED,
        tool_id="filesystem.read",
        tool_call_id="call-001",
    )

    assert event.tool_id == "filesystem.read"
    assert event.tool_call_id == "call-001"
