# Foundry Core

Foundry Core is the local-first AI runtime powering AI Foundry.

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
- Pydantic Settings
- Uvicorn

## Requirements

- Python 3.13
- uv

## Setup

From this directory:

    uv python install 3.13
    uv python pin 3.13
    uv sync --all-groups

## Configuration

Configuration is loaded from environment variables
or the local .env file.

All environment variables use the FOUNDRY_ prefix.

See .env.example for available settings.

Core binds exclusively to 127.0.0.1.

## Development

Start Core:

    uv run foundry-core

Default address:

    http://127.0.0.1:8765

Health endpoint:

    http://127.0.0.1:8765/api/v1/health

API documentation:

    http://127.0.0.1:8765/docs

## Testing

    uv run pytest

## Code quality

    uv run ruff check .
    uv run ruff format --check .
    uv run mypy

## Building

    uv build

## Architecture

- api: HTTP delivery layer
- config: typed application configuration
- observability: structured logging
- main.py: application composition
- __main__.py: executable entry point