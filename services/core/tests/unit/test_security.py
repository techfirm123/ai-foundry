"""Tests for runtime API authentication."""

from fastapi.testclient import TestClient

from foundry_core.config.settings import Settings
from foundry_core.main import create_app

TEST_TOKEN = "test-runtime-token-0123456789abcdef"


def create_authenticated_client() -> TestClient:
    """Create a test client with runtime authentication enabled."""

    settings = Settings(
        _env_file=None,
        environment="test",
        runtime_token=TEST_TOKEN,
    )

    return TestClient(create_app(settings))


def test_api_rejects_missing_bearer_token() -> None:
    """Requests without authentication must be rejected."""

    with create_authenticated_client() as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 401
    assert response.json() == {"detail": "Unauthorized"}
    assert response.headers["www-authenticate"] == "Bearer"


def test_api_rejects_invalid_bearer_token() -> None:
    """Requests with an incorrect token must be rejected."""

    with create_authenticated_client() as client:
        response = client.get(
            "/api/v1/health",
            headers={"Authorization": "Bearer incorrect-token"},
        )

    assert response.status_code == 401


def test_api_accepts_valid_bearer_token() -> None:
    """Requests with a valid token must succeed."""

    with create_authenticated_client() as client:
        response = client.get(
            "/api/v1/health",
            headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        )

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_bearer_scheme_is_case_insensitive() -> None:
    """Authentication scheme matching is case-insensitive."""

    with create_authenticated_client() as client:
        response = client.get(
            "/api/v1/health",
            headers={"Authorization": f"bearer {TEST_TOKEN}"},
        )

    assert response.status_code == 200


def test_non_api_routes_do_not_require_runtime_token() -> None:
    """Development documentation remains available."""

    with create_authenticated_client() as client:
        response = client.get("/openapi.json")

    assert response.status_code == 200
