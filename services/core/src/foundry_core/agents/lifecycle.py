"""Agent execution lifecycle and transition rules."""

from datetime import UTC, datetime

from foundry_core.agents.contracts import (
    AgentExecution,
    AgentExecutionState,
)


class InvalidAgentStateTransition(ValueError):
    """Raised when an agent execution attempts an invalid state transition."""


TERMINAL_STATES = frozenset(
    {
        AgentExecutionState.COMPLETED,
        AgentExecutionState.FAILED,
        AgentExecutionState.CANCELLED,
    }
)


ALLOWED_TRANSITIONS: dict[
    AgentExecutionState,
    frozenset[AgentExecutionState],
] = {
    AgentExecutionState.QUEUED: frozenset(
        {
            AgentExecutionState.PREPARING,
            AgentExecutionState.FAILED,
            AgentExecutionState.CANCELLED,
        }
    ),
    AgentExecutionState.PREPARING: frozenset(
        {
            AgentExecutionState.RUNNING,
            AgentExecutionState.FAILED,
            AgentExecutionState.CANCELLED,
        }
    ),
    AgentExecutionState.RUNNING: frozenset(
        {
            AgentExecutionState.AWAITING_APPROVAL,
            AgentExecutionState.COMPLETED,
            AgentExecutionState.FAILED,
            AgentExecutionState.CANCELLED,
        }
    ),
    AgentExecutionState.AWAITING_APPROVAL: frozenset(
        {
            AgentExecutionState.RUNNING,
            AgentExecutionState.FAILED,
            AgentExecutionState.CANCELLED,
        }
    ),
    AgentExecutionState.COMPLETED: frozenset(),
    AgentExecutionState.FAILED: frozenset(),
    AgentExecutionState.CANCELLED: frozenset(),
}


def can_transition(
    current: AgentExecutionState,
    target: AgentExecutionState,
) -> bool:
    """Return whether a transition between two execution states is allowed."""

    return target in ALLOWED_TRANSITIONS[current]


def transition_execution(
    execution: AgentExecution,
    target: AgentExecutionState,
    *,
    at: datetime | None = None,
    error: str | None = None,
) -> AgentExecution:
    """Return a new execution with a validated state transition.

    This function never mutates the supplied execution.

    A failure transition requires an error description. Terminal states
    cannot transition to another state.
    """

    if not can_transition(execution.state, target):
        raise InvalidAgentStateTransition(
            f"Cannot transition agent execution from '{execution.state.value}' to '{target.value}'."
        )

    timestamp = at or datetime.now(UTC)

    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("Transition timestamp must be timezone-aware.")

    if timestamp < execution.created_at:
        raise ValueError("Transition timestamp cannot precede execution creation.")

    if target == AgentExecutionState.FAILED:
        if error is None or not error.strip():
            raise ValueError("A failure transition requires an error message.")

        normalized_error = error.strip()
    else:
        if error is not None:
            raise ValueError("An error message is only valid for a failure transition.")

        normalized_error = None

    updates: dict[str, object] = {
        "state": target,
        "updated_at": timestamp,
        "error": normalized_error,
    }

    if (
        target
        in {
            AgentExecutionState.PREPARING,
            AgentExecutionState.RUNNING,
        }
        and execution.started_at is None
    ):
        updates["started_at"] = timestamp

    if target in TERMINAL_STATES:
        updates["finished_at"] = timestamp

    return AgentExecution.model_validate(
        {
            **execution.model_dump(),
            **updates,
        }
    )
