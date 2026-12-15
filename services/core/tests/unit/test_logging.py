"""Tests for structured logging."""

import json
import logging

from foundry_core.observability.logging import JsonLogFormatter


def test_json_formatter_produces_structured_output() -> None:
    """Log records are serialized into JSON."""

    record = logging.LogRecord(
        name="foundry_core.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Foundry Core started",
        args=(),
        exc_info=None,
    )

    record.event = "core.started"
    record.environment = "test"

    formatted = JsonLogFormatter().format(record)
    payload = json.loads(formatted)

    assert payload["level"] == "INFO"
    assert payload["logger"] == "foundry_core.test"
    assert payload["message"] == "Foundry Core started"
    assert payload["event"] == "core.started"
    assert payload["environment"] == "test"
    assert "timestamp" in payload
