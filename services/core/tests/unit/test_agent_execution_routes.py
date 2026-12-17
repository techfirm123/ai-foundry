"""Tests for authenticated agent execution API routes."""

import json
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import SecretStr

from foundry_core.agents.contracts import (
    AgentDefinition,
    AgentDefinitionStatus,
    AgentModelConfig,
    utc_now,
)
from foundry_core.config.settings import Settings
from foundry_core.main import create_app
from foundry_core.providers.contracts import (
    ChatCompletionRequest,
    ChatStreamEvent,
    ModelInfo,
)

TEST_TOKEN = "agent-execution-api-test-token"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}
AGENT_ID = "agent-api-test-001"


class RouteTestProvider:
    """Deterministic model provider for API integration tests."""

    async def list_models(self) -> list[ModelInfo]:
        return [
            ModelInfo(
                name="qwen2.5:7b",
                model="qwen2.5:7b",
            )
        ]

    def stream_chat(
        self,
        request: ChatCompletionRequest,
    ) -> AsyncIterator[ChatStreamEvent]:
        async def generate() -> AsyncIterator[ChatStreamEvent]:
            yield ChatStreamEvent(
                event="token",
                model=request.model,
                content="Agent API integration works.",
            )
            yield ChatStreamEvent(
                event="completed",
                model=request.model,
            )

        return generate()


def _create_app(tmp_path: Path):
    settings = Settings(
        environment="test",
        runtime_token=SecretStr(TEST_TOKEN),
        data_dir=tmp_path,
    )
    return create_app(settings)


def _create_agent(
    client: TestClient,
    *,
    status: AgentDefinitionStatus = AgentDefinitionStatus.ACTIVE,
) -> AgentDefinition:
    """Create an agent definition in the app's real SQLite database."""

    repository = client.app.state.agent_repository

    created_at = utc_now()

    definition = AgentDefinition(
        agent_id=AGENT_ID,
        name="API integration agent",
        description="Agent used by execution API tests.",
        instructions="You are a concise test agent.",
        model=AgentModelConfig(
            provider_id="ollama",
            model="qwen2.5:7b",
        ),
        status=AgentDefinitionStatus.DRAFT,
        version=1,
        created_at=created_at,
        updated_at=created_at,
    )

    repository.create(definition)

    if status == AgentDefinitionStatus.DRAFT:
        return definition

    active_definition = definition.model_copy(
        update={
            "status": status,
            "version": 2,
            "updated_at": utc_now(),
        }
    )

    return repository.update(
        active_definition,
        expected_version=1,
    )


def _configure_provider(client: TestClient) -> None:
    """Replace the Ollama dependency with a deterministic fake provider."""

    client.app.state.agent_providers["ollama"] = RouteTestProvider()


def test_start_execution_streams_and_persists_events(
    tmp_path: Path,
) -> None:
    application = _create_app(tmp_path)

    with TestClient(application) as client:
        _create_agent(client)
        _configure_provider(client)

        response = client.post(
            f"/api/v1/agents/{AGENT_ID}/executions",
            headers=AUTH_HEADERS,
            json={
                "agent_id": AGENT_ID,
                "message": "Verify the execution API.",
            },
        )

        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/x-ndjson")

        events = [json.loads(line) for line in response.text.splitlines() if line.strip()]

        assert len(events) == 5
        assert [event["sequence"] for event in events] == [1, 2, 3, 4, 5]
        assert events[-1]["event"] == "run_completed"

        message_events = [event for event in events if event["event"] == "message_delta"]

        assert len(message_events) == 1
        assert message_events[0]["content"] == "Agent API integration works."

        execution_id = events[0]["execution_id"]

        status_response = client.get(
            f"/api/v1/agents/executions/{execution_id}",
            headers=AUTH_HEADERS,
        )

        assert status_response.status_code == 200
        assert status_response.json()["state"] == "completed"

        replay_response = client.get(
            f"/api/v1/agents/executions/{execution_id}/events",
            headers=AUTH_HEADERS,
        )

        assert replay_response.status_code == 200

        replayed_events = replay_response.json()
        assert len(replayed_events) == 5
        assert replayed_events == events


def test_execution_event_replay_supports_sequence_cursor(
    tmp_path: Path,
) -> None:
    application = _create_app(tmp_path)

    with TestClient(application) as client:
        _create_agent(client)
        _configure_provider(client)

        response = client.post(
            f"/api/v1/agents/{AGENT_ID}/executions",
            headers=AUTH_HEADERS,
            json={
                "agent_id": AGENT_ID,
                "message": "Test event pagination.",
            },
        )

        assert response.status_code == 200

        events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
        execution_id = events[0]["execution_id"]

        replay_response = client.get(
            f"/api/v1/agents/executions/{execution_id}/events",
            params={
                "after_sequence": 2,
                "limit": 2,
            },
            headers=AUTH_HEADERS,
        )

        assert replay_response.status_code == 200

        replayed_events = replay_response.json()

        assert [event["sequence"] for event in replayed_events] == [3, 4]


def test_execution_api_requires_runtime_authentication(
    tmp_path: Path,
) -> None:
    application = _create_app(tmp_path)

    with TestClient(application) as client:
        response = client.get(
            "/api/v1/agents/executions/execution-does-not-exist",
        )

        assert response.status_code == 401


def test_start_execution_rejects_unknown_agent(
    tmp_path: Path,
) -> None:
    application = _create_app(tmp_path)

    with TestClient(application) as client:
        response = client.post(
            f"/api/v1/agents/{AGENT_ID}/executions",
            headers=AUTH_HEADERS,
            json={
                "agent_id": AGENT_ID,
                "message": "This agent does not exist.",
            },
        )

        assert response.status_code == 404


def test_start_execution_rejects_inactive_agent(
    tmp_path: Path,
) -> None:
    application = _create_app(tmp_path)

    with TestClient(application) as client:
        _create_agent(
            client,
            status=AgentDefinitionStatus.DRAFT,
        )
        _configure_provider(client)

        response = client.post(
            f"/api/v1/agents/{AGENT_ID}/executions",
            headers=AUTH_HEADERS,
            json={
                "agent_id": AGENT_ID,
                "message": "This draft agent must not execute.",
            },
        )

        assert response.status_code == 409


def test_start_execution_rejects_mismatched_agent_id(
    tmp_path: Path,
) -> None:
    application = _create_app(tmp_path)

    with TestClient(application) as client:
        _create_agent(client)
        _configure_provider(client)

        response = client.post(
            f"/api/v1/agents/{AGENT_ID}/executions",
            headers=AUTH_HEADERS,
            json={
                "agent_id": "agent-another-id",
                "message": "The URL and payload must match.",
            },
        )

        assert response.status_code == 422


def test_get_execution_returns_not_found_for_unknown_execution(
    tmp_path: Path,
) -> None:
    application = _create_app(tmp_path)

    with TestClient(application) as client:
        response = client.get(
            "/api/v1/agents/executions/execution-does-not-exist",
            headers=AUTH_HEADERS,
        )

        assert response.status_code == 404


def test_event_replay_rejects_invalid_pagination(
    tmp_path: Path,
) -> None:
    application = _create_app(tmp_path)

    with TestClient(application) as client:
        response = client.get(
            "/api/v1/agents/executions/execution-does-not-exist/events",
            params={
                "after_sequence": -1,
                "limit": 0,
            },
            headers=AUTH_HEADERS,
        )

        assert response.status_code == 422
