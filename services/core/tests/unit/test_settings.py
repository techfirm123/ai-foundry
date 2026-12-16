"""Tests for application settings."""

import pytest
from pydantic import SecretStr, ValidationError

from foundry_core.config.settings import Settings


@pytest.fixture(autouse=True)
def clean_foundry_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prevent developer environment variables from affecting tests."""

    variables = (
        "FOUNDRY_APP_NAME",
        "FOUNDRY_ENVIRONMENT",
        "FOUNDRY_HOST",
        "FOUNDRY_PORT",
        "FOUNDRY_LOG_LEVEL",
        "FOUNDRY_RUNTIME_TOKEN",
        "FOUNDRY_OLLAMA_BASE_URL",
    )

    for variable in variables:
        monkeypatch.delenv(variable, raising=False)


def test_default_settings_are_valid() -> None:
    """Default configuration uses safe local development settings."""

    settings = Settings(_env_file=None)

    assert settings.app_name == "AI Foundry Core"
    assert settings.environment == "development"
    assert settings.host == "127.0.0.1"
    assert settings.port == 8765
    assert settings.log_level == "INFO"
    assert settings.runtime_token is None
    assert settings.ollama_base_url == "http://127.0.0.1:11434"


def test_environment_variables_override_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Environment variables override default settings."""

    monkeypatch.setenv("FOUNDRY_PORT", "9876")
    monkeypatch.setenv("FOUNDRY_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("FOUNDRY_RUNTIME_TOKEN", "environment-token")
    monkeypatch.setenv(
        "FOUNDRY_OLLAMA_BASE_URL",
        "http://localhost:11434/",
    )

    settings = Settings(_env_file=None)

    assert settings.port == 9876
    assert settings.log_level == "DEBUG"
    assert settings.runtime_token is not None
    assert settings.runtime_token.get_secret_value() == "environment-token"
    assert settings.ollama_base_url == "http://localhost:11434"


def test_non_loopback_host_is_rejected() -> None:
    """Core must not bind to an externally accessible address."""

    with pytest.raises(ValidationError):
        Settings(_env_file=None, host="0.0.0.0")


def test_invalid_port_is_rejected() -> None:
    """Port must be within the configured allowed range."""

    with pytest.raises(ValidationError):
        Settings(_env_file=None, port=70000)


def test_non_loopback_ollama_url_is_rejected() -> None:
    """Ollama integration must not target external hosts."""

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            ollama_base_url="http://example.com:11434",
        )


def test_ollama_url_with_credentials_is_rejected() -> None:
    """Ollama URL must not contain embedded credentials."""

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            ollama_base_url="http://user:password@127.0.0.1:11434",
        )


def test_ollama_url_with_path_is_rejected() -> None:
    """Only the provider origin is configurable."""

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            ollama_base_url="http://127.0.0.1:11434/custom",
        )


def test_empty_runtime_token_is_rejected() -> None:
    """Empty authentication tokens must not be accepted."""

    with pytest.raises(ValidationError):
        Settings(_env_file=None, runtime_token=SecretStr("   "))


def test_production_requires_runtime_token() -> None:
    """Production configuration requires authentication."""

    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production")


def test_production_accepts_runtime_token() -> None:
    """Production configuration works when authentication is configured."""

    settings = Settings(
        _env_file=None,
        environment="production",
        runtime_token="production-test-token",
    )

    assert settings.runtime_token is not None


def test_runtime_token_is_hidden_from_settings_repr() -> None:
    """Settings representation must not expose the runtime token."""

    settings = Settings(
        _env_file=None,
        runtime_token="very-secret-token",
    )

    assert "very-secret-token" not in repr(settings)
