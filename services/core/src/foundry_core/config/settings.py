"""Typed application settings."""

import ipaddress
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

CORE_ROOT = Path(__file__).resolve().parents[3]


def validate_loopback_url(value: str) -> str:
    """Allow only HTTP URLs pointing to a loopback address."""

    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname

        if (
            parsed.scheme != "http"
            or hostname is None
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError

        if hostname.casefold() != "localhost":
            if not ipaddress.ip_address(hostname).is_loopback:
                raise ValueError

        _ = parsed.port

    except ValueError as error:
        raise ValueError(
            "Ollama URL must be an HTTP loopback URL, such as http://127.0.0.1:11434"
        ) from error

    return value.rstrip("/")


class Settings(BaseSettings):
    """Configuration loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_prefix="FOUNDRY_",
        env_file=CORE_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    app_name: str = "AI Foundry Core"

    environment: Literal["development", "test", "production"] = "development"

    host: Literal["127.0.0.1"] = "127.0.0.1"

    port: int = Field(default=8765, ge=1024, le=65535)

    log_level: LogLevel = "INFO"

    runtime_token: SecretStr | None = Field(default=None, repr=False)

    ollama_base_url: str = "http://127.0.0.1:11434"

    @field_validator("ollama_base_url")
    @classmethod
    def validate_ollama_base_url(cls, value: str) -> str:
        """Prevent non-loopback provider endpoints."""

        return validate_loopback_url(value)

    @field_validator("runtime_token")
    @classmethod
    def validate_runtime_token(
        cls,
        value: SecretStr | None,
    ) -> SecretStr | None:
        """Reject empty runtime authentication tokens."""

        if value is not None and not value.get_secret_value().strip():
            raise ValueError("Runtime authentication token cannot be empty")

        return value

    @model_validator(mode="after")
    def validate_production_authentication(self) -> "Settings":
        """Require runtime authentication in production."""

        if self.environment == "production" and self.runtime_token is None:
            raise ValueError("FOUNDRY_RUNTIME_TOKEN is required in production")

        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings, excluding dotenv files in packaged builds."""

    if getattr(sys, "frozen", False):
        # Pydantic Settings supports this runtime option, although its
        # private constructor argument is not exposed in the Mypy signature.
        return Settings(_env_file=None)  # type: ignore[call-arg]

    return Settings()
