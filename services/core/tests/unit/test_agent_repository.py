"""Tests for persistent agent-definition repository operations."""

from datetime import UTC, datetime, timedelta

import pytest

from foundry_core.agents.contracts import (
    AgentDefinition,
    AgentDefinitionStatus,
)
from foundry_core.agents.repository import (
    AgentAlreadyExistsError,
    AgentNotFoundError,
    AgentVersionConflictError,
    ArchivedAgentError,
    SQLiteAgentRepository,
)
from foundry_core.storage.database import SQLiteDatabase

CREATED_AT = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


@pytest.fixture
def repository(tmp_path) -> SQLiteAgentRepository:
    database = SQLiteDatabase(tmp_path / "foundry.sqlite3")
    return SQLiteAgentRepository(database)


def create_definition(
    agent_id: str = "research-specialist",
    *,
    name: str = "Research Specialist",
    created_at: datetime = CREATED_AT,
    updated_at: datetime = CREATED_AT,
) -> AgentDefinition:
    return AgentDefinition(
        agent_id=agent_id,
        name=name,
        description="Performs focused research tasks.",
        instructions="Research carefully and provide evidence-based answers.",
        model={
            "provider_id": "ollama",
            "model": "qwen3.5:9b",
            "options": {
                "temperature": 0.5,
                "top_p": 0.9,
                "top_k": 40,
                "seed": None,
                "num_predict": 1024,
            },
        },
        tool_policy={
            "allowed_tool_ids": ["search.web"],
            "approval_mode": "require_all",
        },
        status=AgentDefinitionStatus.DRAFT,
        version=1,
        created_at=created_at,
        updated_at=updated_at,
    )


def test_repository_persists_and_retrieves_agent(
    repository: SQLiteAgentRepository,
) -> None:
    definition = create_definition()

    repository.create(definition)

    retrieved = repository.get(definition.agent_id)

    assert retrieved == definition
    assert retrieved is not None
    assert retrieved.model.model == "qwen3.5:9b"
    assert retrieved.model.options.num_predict == 1024
    assert retrieved.tool_policy.allowed_tool_ids == ["search.web"]


def test_repository_returns_none_for_unknown_agent(
    repository: SQLiteAgentRepository,
) -> None:
    assert repository.get("missing-agent") is None


def test_repository_rejects_duplicate_agent_ids(
    repository: SQLiteAgentRepository,
) -> None:
    definition = create_definition()

    repository.create(definition)

    with pytest.raises(AgentAlreadyExistsError):
        repository.create(definition)


def test_repository_only_creates_draft_definitions(
    repository: SQLiteAgentRepository,
) -> None:
    definition = create_definition().model_copy(update={"status": AgentDefinitionStatus.ACTIVE})

    with pytest.raises(ValueError, match="draft status"):
        repository.create(definition)


def test_repository_lists_all_agents(
    repository: SQLiteAgentRepository,
) -> None:
    first = create_definition(
        "research-specialist",
        name="Research Specialist",
        updated_at=CREATED_AT + timedelta(seconds=1),
    )
    second = create_definition(
        "coding-specialist",
        name="Coding Specialist",
        updated_at=CREATED_AT + timedelta(seconds=2),
    )

    repository.create(first)
    repository.create(second)

    agents = repository.list()

    assert [agent.agent_id for agent in agents] == [
        "coding-specialist",
        "research-specialist",
    ]


def test_repository_filters_by_status(
    repository: SQLiteAgentRepository,
) -> None:
    draft = create_definition("draft-agent")
    active_draft = create_definition("active-agent")

    repository.create(draft)
    repository.create(active_draft)

    active = active_draft.model_copy(
        update={
            "status": AgentDefinitionStatus.ACTIVE,
            "version": 2,
            "updated_at": CREATED_AT + timedelta(seconds=1),
        }
    )

    repository.update(active, expected_version=1)

    drafts = repository.list(status=AgentDefinitionStatus.DRAFT)
    actives = repository.list(status=AgentDefinitionStatus.ACTIVE)

    assert [agent.agent_id for agent in drafts] == ["draft-agent"]
    assert [agent.agent_id for agent in actives] == ["active-agent"]


def test_repository_supports_limit_and_offset(
    repository: SQLiteAgentRepository,
) -> None:
    for index in range(3):
        repository.create(
            create_definition(
                f"agent-{index}",
                name=f"Agent {index}",
                updated_at=CREATED_AT + timedelta(seconds=index),
            )
        )

    page = repository.list(limit=1, offset=1)

    assert len(page) == 1
    assert page[0].agent_id == "agent-1"


@pytest.mark.parametrize(
    ("limit", "offset"),
    [
        (0, 0),
        (201, 0),
        (10, -1),
    ],
)
def test_repository_rejects_invalid_pagination(
    repository: SQLiteAgentRepository,
    limit: int,
    offset: int,
) -> None:
    with pytest.raises(ValueError):
        repository.list(limit=limit, offset=offset)


def test_repository_updates_with_expected_version(
    repository: SQLiteAgentRepository,
) -> None:
    definition = create_definition()
    repository.create(definition)

    updated = definition.model_copy(
        update={
            "name": "Updated Research Specialist",
            "version": 2,
            "updated_at": CREATED_AT + timedelta(seconds=10),
        }
    )

    result = repository.update(
        updated,
        expected_version=1,
    )

    assert result.version == 2

    retrieved = repository.get(definition.agent_id)

    assert retrieved is not None
    assert retrieved.name == "Updated Research Specialist"
    assert retrieved.version == 2
    assert retrieved.created_at == CREATED_AT


def test_repository_rejects_stale_updates(
    repository: SQLiteAgentRepository,
) -> None:
    definition = create_definition()
    repository.create(definition)

    first_update = definition.model_copy(
        update={
            "name": "First update",
            "version": 2,
            "updated_at": CREATED_AT + timedelta(seconds=10),
        }
    )

    repository.update(first_update, expected_version=1)

    stale_update = definition.model_copy(
        update={
            "name": "Stale update",
            "version": 2,
            "updated_at": CREATED_AT + timedelta(seconds=20),
        }
    )

    with pytest.raises(AgentVersionConflictError):
        repository.update(stale_update, expected_version=1)

    retrieved = repository.get(definition.agent_id)

    assert retrieved is not None
    assert retrieved.name == "First update"


def test_repository_rejects_archived_agent_updates(
    repository: SQLiteAgentRepository,
) -> None:
    definition = create_definition()
    repository.create(definition)

    archived = definition.model_copy(
        update={
            "status": AgentDefinitionStatus.ARCHIVED,
            "version": 2,
            "updated_at": CREATED_AT + timedelta(seconds=1),
        }
    )

    repository.update(archived, expected_version=1)

    attempted_update = archived.model_copy(
        update={
            "name": "Attempted archived update",
            "version": 3,
            "updated_at": CREATED_AT + timedelta(seconds=2),
        }
    )

    with pytest.raises(ArchivedAgentError):
        repository.update(attempted_update, expected_version=2)


def test_repository_update_rejects_missing_agent(
    repository: SQLiteAgentRepository,
) -> None:
    definition = create_definition()

    with pytest.raises(AgentNotFoundError):
        repository.update(
            definition.model_copy(update={"version": 2}),
            expected_version=1,
        )


def test_repository_requires_consecutive_versions(
    repository: SQLiteAgentRepository,
) -> None:
    definition = create_definition()
    repository.create(definition)

    invalid_update = definition.model_copy(update={"version": 3})

    with pytest.raises(ValueError, match="expected_version"):
        repository.update(
            invalid_update,
            expected_version=1,
        )


def test_repository_persists_multiple_independent_agents(
    repository: SQLiteAgentRepository,
) -> None:
    first = create_definition("research-specialist")
    second = create_definition(
        "coding-specialist",
        name="Coding Specialist",
    )

    repository.create(first)
    repository.create(second)

    assert repository.get("research-specialist") == first
    assert repository.get("coding-specialist") == second


def test_agent_definitions_survive_repository_recreation(tmp_path) -> None:
    database_path = tmp_path / "foundry.sqlite3"
    definition = create_definition()

    first_repository = SQLiteAgentRepository(SQLiteDatabase(database_path))

    first_repository.create(definition)

    # Simulate a new Core process opening the same database.
    second_repository = SQLiteAgentRepository(SQLiteDatabase(database_path))

    retrieved = second_repository.get(definition.agent_id)

    assert retrieved == definition
