"""Tests for agent execution lifecycle transitions."""

from datetime import UTC, datetime, timedelta

import pytest

from foundry_core.agents.contracts import (
    AgentExecution,
    AgentExecutionState,
)
from foundry_core.agents.lifecycle import (
    TERMINAL_STATES,
    InvalidAgentStateTransition,
    can_transition,
    transition_execution,
)

CREATED_AT = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


def _create_execution() -> AgentExecution:
    return AgentExecution(
        execution_id="execution-001",
        agent_id="research-specialist",
        created_at=CREATED_AT,
        updated_at=CREATED_AT,
    )


def test_new_execution_starts_queued() -> None:
    execution = _create_execution()

    assert execution.state == AgentExecutionState.QUEUED
    assert execution.started_at is None
    assert execution.finished_at is None
    assert execution.error is None


def test_queued_execution_can_enter_preparing() -> None:
    execution = _create_execution()

    updated = transition_execution(
        execution,
        AgentExecutionState.PREPARING,
        at=CREATED_AT + timedelta(seconds=1),
    )

    assert updated.state == AgentExecutionState.PREPARING
    assert updated.started_at == CREATED_AT + timedelta(seconds=1)
    assert updated.finished_at is None


def test_execution_can_start_running() -> None:
    execution = transition_execution(
        _create_execution(),
        AgentExecutionState.PREPARING,
        at=CREATED_AT + timedelta(seconds=1),
    )

    updated = transition_execution(
        execution,
        AgentExecutionState.RUNNING,
        at=CREATED_AT + timedelta(seconds=2),
    )

    assert updated.state == AgentExecutionState.RUNNING
    assert updated.started_at == CREATED_AT + timedelta(seconds=1)


def test_execution_can_wait_for_approval_and_resume() -> None:
    running = transition_execution(
        _create_execution(),
        AgentExecutionState.PREPARING,
        at=CREATED_AT + timedelta(seconds=1),
    )

    running = transition_execution(
        running,
        AgentExecutionState.RUNNING,
        at=CREATED_AT + timedelta(seconds=2),
    )

    awaiting_approval = transition_execution(
        running,
        AgentExecutionState.AWAITING_APPROVAL,
        at=CREATED_AT + timedelta(seconds=3),
    )

    assert awaiting_approval.state == AgentExecutionState.AWAITING_APPROVAL

    resumed = transition_execution(
        awaiting_approval,
        AgentExecutionState.RUNNING,
        at=CREATED_AT + timedelta(seconds=4),
    )

    assert resumed.state == AgentExecutionState.RUNNING
    assert resumed.started_at == CREATED_AT + timedelta(seconds=1)


@pytest.mark.parametrize(
    "terminal_state",
    [
        AgentExecutionState.COMPLETED,
        AgentExecutionState.CANCELLED,
    ],
)
def test_running_execution_can_reach_terminal_state(
    terminal_state: AgentExecutionState,
) -> None:
    running = transition_execution(
        _create_execution(),
        AgentExecutionState.PREPARING,
        at=CREATED_AT + timedelta(seconds=1),
    )

    running = transition_execution(
        running,
        AgentExecutionState.RUNNING,
        at=CREATED_AT + timedelta(seconds=2),
    )

    finished = transition_execution(
        running,
        terminal_state,
        at=CREATED_AT + timedelta(seconds=3),
    )

    assert finished.state == terminal_state
    assert finished.finished_at == CREATED_AT + timedelta(seconds=3)


def test_failure_requires_error_message() -> None:
    with pytest.raises(ValueError, match="requires an error"):
        transition_execution(
            _create_execution(),
            AgentExecutionState.FAILED,
            at=CREATED_AT + timedelta(seconds=1),
        )


def test_failure_records_error_and_finish_time() -> None:
    running = transition_execution(
        _create_execution(),
        AgentExecutionState.PREPARING,
        at=CREATED_AT + timedelta(seconds=1),
    )

    running = transition_execution(
        running,
        AgentExecutionState.RUNNING,
        at=CREATED_AT + timedelta(seconds=2),
    )

    failed = transition_execution(
        running,
        AgentExecutionState.FAILED,
        at=CREATED_AT + timedelta(seconds=3),
        error="The model provider became unavailable.",
    )

    assert failed.state == AgentExecutionState.FAILED
    assert failed.error == "The model provider became unavailable."
    assert failed.finished_at == CREATED_AT + timedelta(seconds=3)


def test_queued_execution_can_be_cancelled_before_start() -> None:
    cancelled = transition_execution(
        _create_execution(),
        AgentExecutionState.CANCELLED,
        at=CREATED_AT + timedelta(seconds=1),
    )

    assert cancelled.state == AgentExecutionState.CANCELLED
    assert cancelled.started_at is None
    assert cancelled.finished_at == CREATED_AT + timedelta(seconds=1)


def test_terminal_states_have_no_outgoing_transitions() -> None:
    assert TERMINAL_STATES == {
        AgentExecutionState.COMPLETED,
        AgentExecutionState.FAILED,
        AgentExecutionState.CANCELLED,
    }

    for current in TERMINAL_STATES:
        for target in AgentExecutionState:
            assert not can_transition(current, target)


def test_invalid_transition_raises_domain_error() -> None:
    execution = _create_execution()

    with pytest.raises(InvalidAgentStateTransition):
        transition_execution(
            execution,
            AgentExecutionState.COMPLETED,
            at=CREATED_AT + timedelta(seconds=1),
        )


def test_transition_does_not_mutate_original_execution() -> None:
    original = _create_execution()

    updated = transition_execution(
        original,
        AgentExecutionState.PREPARING,
        at=CREATED_AT + timedelta(seconds=1),
    )

    assert original.state == AgentExecutionState.QUEUED
    assert updated.state == AgentExecutionState.PREPARING


def test_transition_rejects_naive_timestamp() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        transition_execution(
            _create_execution(),
            AgentExecutionState.PREPARING,
            at=datetime(2026, 12, 16, 12, 0),
        )


def test_transition_rejects_timestamp_before_creation() -> None:
    with pytest.raises(ValueError, match="cannot precede"):
        transition_execution(
            _create_execution(),
            AgentExecutionState.PREPARING,
            at=CREATED_AT - timedelta(seconds=1),
        )
