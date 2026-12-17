"""Integration tests for authenticated agent-management endpoints."""

from pathlib import Path

from fastapi.testclient import TestClient

from foundry_core.config.settings import Settings
from foundry_core.main import create_app
from foundry_core.providers.contracts import ModelInfo

TEST_TOKEN = "test-agent-runtime-token-0123456789abcdef"
AUTH_HEADERS = {
    "Authorization": f"Bearer {TEST_TOKEN}",
}


class FakeModelProvider:
    """Minimal model provider used by agent activation tests."""

    def __init__(self, models: list[ModelInfo]) -> None:
        self.models = models

    async def list_models(self) -> list[ModelInfo]:
        return self.models


def create_test_app(
    data_dir: Path,
    *,
    models: list[ModelInfo] | None = None,
):
    """Create a test application with isolated persistent storage."""

    settings = Settings(
        _env_file=None,
        environment="test",
        runtime_token=TEST_TOKEN,
        data_dir=data_dir,
    )

    application = create_app(settings)

    application.state.ollama_provider = FakeModelProvider(
        models
        if models is not None
        else [
            ModelInfo(
                name="qwen3.5:9b",
                model="qwen3.5:9b",
            )
        ]
    )

    return application


def create_agent_payload() -> dict:
    """Return a valid agent creation request."""

    return {
        "name": "Research Specialist",
        "description": "Performs focused research tasks.",
        "instructions": ("Research carefully and provide evidence-based answers."),
        "model": {
            "provider_id": "ollama",
            "model": "qwen3.5:9b",
            "options": {
                "temperature": 0.5,
                "top_p": 0.9,
                "top_k": 40,
                "num_predict": 1024,
            },
        },
        "tool_policy": {
            "allowed_tool_ids": [],
            "approval_mode": "require_all",
        },
    }


def create_agent(client: TestClient) -> dict:
    """Create an agent and return its response body."""

    response = client.post(
        "/api/v1/agents",
        json=create_agent_payload(),
        headers=AUTH_HEADERS,
    )

    assert response.status_code == 201

    return response.json()


def test_create_agent_returns_draft_definition(tmp_path: Path) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application) as client:
        response = client.post(
            "/api/v1/agents",
            json=create_agent_payload(),
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 201

    result = response.json()

    assert result["agent_id"].startswith("agent-")
    assert result["name"] == "Research Specialist"
    assert result["status"] == "draft"
    assert result["version"] == 1
    assert result["model"]["provider_id"] == "ollama"
    assert result["tool_policy"]["allowed_tool_ids"] == []
    assert result["tool_policy"]["approval_mode"] == "require_all"


def test_list_agents_returns_created_definitions(tmp_path: Path) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application) as client:
        created = create_agent(client)

        response = client.get(
            "/api/v1/agents",
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["agent_id"] == created["agent_id"]


def test_get_agent_returns_definition(tmp_path: Path) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application) as client:
        created = create_agent(client)

        response = client.get(
            f"/api/v1/agents/{created['agent_id']}",
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 200
    assert response.json()["agent_id"] == created["agent_id"]


def test_get_unknown_agent_returns_404(tmp_path: Path) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application) as client:
        response = client.get(
            "/api/v1/agents/missing-agent",
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 404


def test_update_agent_increments_version(tmp_path: Path) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application) as client:
        created = create_agent(client)

        payload = create_agent_payload()
        payload.update(
            {
                "expected_version": 1,
                "name": "Updated Research Specialist",
            }
        )

        response = client.put(
            f"/api/v1/agents/{created['agent_id']}",
            json=payload,
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated Research Specialist"
    assert response.json()["version"] == 2
    assert response.json()["status"] == "draft"


def test_activate_agent_validates_model_and_increments_version(
    tmp_path: Path,
) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application) as client:
        created = create_agent(client)

        response = client.post(
            f"/api/v1/agents/{created['agent_id']}/activate",
            json={"expected_version": 1},
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 200
    assert response.json()["status"] == "active"
    assert response.json()["version"] == 2


def test_activation_rejects_unavailable_model(tmp_path: Path) -> None:
    application = create_test_app(
        tmp_path,
        models=[
            ModelInfo(
                name="different-model",
                model="different-model",
            )
        ],
    )

    with TestClient(application) as client:
        created = create_agent(client)

        response = client.post(
            f"/api/v1/agents/{created['agent_id']}/activate",
            json={"expected_version": 1},
            headers=AUTH_HEADERS,
        )

        retrieved = client.get(
            f"/api/v1/agents/{created['agent_id']}",
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 422
    assert "not currently installed" in response.json()["detail"]
    assert retrieved.json()["status"] == "draft"
    assert retrieved.json()["version"] == 1


def test_activation_rejects_unknown_provider(tmp_path: Path) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application) as client:
        payload = create_agent_payload()
        payload["model"]["provider_id"] = "unknown-provider"

        response = client.post(
            "/api/v1/agents",
            json=payload,
            headers=AUTH_HEADERS,
        )

        agent_id = response.json()["agent_id"]

        activation = client.post(
            f"/api/v1/agents/{agent_id}/activate",
            json={"expected_version": 1},
            headers=AUTH_HEADERS,
        )

    assert activation.status_code == 422
    assert "not registered" in activation.json()["detail"]


def test_updating_active_agent_returns_it_to_draft(
    tmp_path: Path,
) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application) as client:
        created = create_agent(client)

        activated = client.post(
            f"/api/v1/agents/{created['agent_id']}/activate",
            json={"expected_version": 1},
            headers=AUTH_HEADERS,
        )

        assert activated.status_code == 200

        payload = create_agent_payload()
        payload.update(
            {
                "expected_version": 2,
                "name": "Revised Research Specialist",
            }
        )

        updated = client.put(
            f"/api/v1/agents/{created['agent_id']}",
            json=payload,
            headers=AUTH_HEADERS,
        )

    assert updated.status_code == 200
    assert updated.json()["name"] == "Revised Research Specialist"
    assert updated.json()["status"] == "draft"
    assert updated.json()["version"] == 3


def test_archive_agent_preserves_definition(tmp_path: Path) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application) as client:
        created = create_agent(client)

        response = client.post(
            f"/api/v1/agents/{created['agent_id']}/archive",
            json={"expected_version": 1},
            headers=AUTH_HEADERS,
        )

        retrieved = client.get(
            f"/api/v1/agents/{created['agent_id']}",
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 200
    assert response.json()["status"] == "archived"
    assert response.json()["version"] == 2

    assert retrieved.status_code == 200
    assert retrieved.json()["name"] == "Research Specialist"


def test_archived_agent_cannot_be_updated(tmp_path: Path) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application) as client:
        created = create_agent(client)

        client.post(
            f"/api/v1/agents/{created['agent_id']}/archive",
            json={"expected_version": 1},
            headers=AUTH_HEADERS,
        )

        payload = create_agent_payload()
        payload.update(
            {
                "expected_version": 2,
                "name": "Attempted Update",
            }
        )

        response = client.put(
            f"/api/v1/agents/{created['agent_id']}",
            json=payload,
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 409
    assert "Archived agent" in response.json()["detail"]


def test_stale_agent_update_returns_409(tmp_path: Path) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application) as client:
        created = create_agent(client)

        payload = create_agent_payload()
        payload.update(
            {
                "expected_version": 7,
                "name": "Stale Update",
            }
        )

        response = client.put(
            f"/api/v1/agents/{created['agent_id']}",
            json=payload,
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 409


def test_list_agents_filters_by_status(tmp_path: Path) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application) as client:
        created = create_agent(client)

        client.post(
            f"/api/v1/agents/{created['agent_id']}/activate",
            json={"expected_version": 1},
            headers=AUTH_HEADERS,
        )

        draft = client.post(
            "/api/v1/agents",
            json=create_agent_payload(),
            headers=AUTH_HEADERS,
        )

        assert draft.status_code == 201

        response = client.get(
            "/api/v1/agents",
            params={"status": "active"},
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["status"] == "active"


def test_agent_routes_require_runtime_authentication(
    tmp_path: Path,
) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application) as client:
        response = client.get("/api/v1/agents")

    assert response.status_code == 401


def test_agent_database_is_initialized_during_core_startup(
    tmp_path: Path,
) -> None:
    application = create_test_app(tmp_path)

    with TestClient(application):
        database_path = tmp_path / "foundry.sqlite3"

        assert database_path.is_file()
        assert application.state.database.schema_version == 3
        assert application.state.agent_repository is not None
        assert "ollama" in application.state.agent_providers


def test_agent_definitions_survive_core_application_restart(
    tmp_path: Path,
) -> None:
    first_application = create_test_app(tmp_path)

    with TestClient(first_application) as first_client:
        created = create_agent(first_client)

    second_application = create_test_app(tmp_path)

    with TestClient(second_application) as second_client:
        response = second_client.get(
            f"/api/v1/agents/{created['agent_id']}",
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 200
    assert response.json()["agent_id"] == created["agent_id"]
    assert response.json()["name"] == "Research Specialist"
