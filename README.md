# AI Foundry

A personal, local-first AI engineering platform.

## Vision

AI Foundry provides a reusable engineering foundation for understanding,
experimenting with and building intelligent applications.

**Build anything. Understand everything.**

## Architecture

- `apps/desktop` — Tauri desktop application.
- `services/core` — Python AI runtime.
- `packages` — Shared packages when justified.
- `docs` — Architecture, decisions and development documentation.

## Technology

- Tauri 2
- React and TypeScript
- Rust
- Python 3.13
- FastAPI
- SQLite
- Ollama
- pnpm
- uv

## Development

### Desktop

Install dependencies from the repository root:

    pnpm install

Run the desktop application:

    pnpm desktop:dev

### Core

    cd services/core
    uv python pin 3.13
    uv sync --all-groups

Start Core:

    uv run uvicorn foundry_core.main:app --reload --host 127.0.0.1 --port 8765

### Testing

Frontend type checking:

    pnpm desktop:typecheck

Frontend production build:

    pnpm desktop:web:build

Core tests:

    cd services/core
    uv run pytest

Rust tests:

    cd apps/desktop/src-tauri
    cargo test

## Current milestone

FND-001 — Engineering Foundation

## Product principles

- Personal-first.
- Local-first.
- Production-oriented.
- Modular without premature abstraction.
- Independent applications must not depend on Foundry to operate.