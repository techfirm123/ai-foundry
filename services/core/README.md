# Foundry Core

Foundry Core is the local AI runtime powering AI Foundry.

## Responsibilities

- Model provider integrations
- Model inference and streaming
- Agent execution
- Context and memory management
- Tool execution
- Workflow orchestration
- Execution observability

## Technology

- Python 3.13
- FastAPI
- Pydantic
- SQLite (introduced in a later milestone)

## Requirements

- Python 3.13
- uv

## Setup

From this directory:

    uv python pin 3.13
    uv sync --all-groups

## Development

Start the API:

    uv run uvicorn foundry_core.main:app --reload --host 127.0.0.1 --port 8765

API documentation:

    http://127.0.0.1:8765/docs

Health endpoint:

    http://127.0.0.1:8765/api/v1/health

## Tests

    uv run pytest

## Code quality

    uv run ruff check .
    uv run ruff format --check .
    uv run mypy