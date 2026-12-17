"""Tests for persistent application data directory settings."""

import pytest
from pydantic import ValidationError

from foundry_core.config.settings import (
    APP_DATA_DIRECTORY_NAME,
    Settings,
    default_data_dir,
)


def test_default_data_directory_is_absolute() -> None:
    data_dir = default_data_dir()

    assert data_dir.is_absolute()
    assert data_dir.name == APP_DATA_DIRECTORY_NAME


def test_data_directory_can_be_overridden_by_environment(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    monkeypatch.setenv("FOUNDRY_DATA_DIR", str(tmp_path))

    settings = Settings(_env_file=None)

    assert settings.data_dir == tmp_path.resolve()


def test_data_directory_rejects_relative_paths() -> None:
    with pytest.raises(ValidationError, match="absolute path"):
        Settings(
            _env_file=None,
            data_dir="relative/foundry-data",
        )


def test_data_directory_expands_user_home(tmp_path) -> None:
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "foundry-data",
    )

    assert settings.data_dir.is_absolute()
    assert settings.data_dir == (tmp_path / "foundry-data").resolve()
