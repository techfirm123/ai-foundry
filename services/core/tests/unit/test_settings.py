"""Tests for application settings."""

import pytest
from pydantic import ValidationError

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


def test_environment_variables_override_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Environment variables override default settings."""

    monkeypatch.setenv("FOUNDRY_PORT", "9876")
    monkeypatch.setenv("FOUNDRY_LOG_LEVEL", "DEBUG")

    settings = Settings(_env_file=None)

    assert settings.port == 9876
    assert settings.log_level == "DEBUG"


def test_non_loopback_host_is_rejected() -> None:
    """Core must not bind to an externally accessible address."""

    with pytest.raises(ValidationError):
        Settings(_env_file=None, host="0.0.0.0")


def test_invalid_port_is_rejected() -> None:
    """Port must be within the configured allowed range."""

    with pytest.raises(ValidationError):
        Settings(_env_file=None, port=70000)
