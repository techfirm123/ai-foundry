# AI Foundry

A personal, local-first AI engineering platform.

**Build anything. Understand everything.**

## Vision

AI Foundry provides a reusable engineering foundation for understanding,
experimenting with and building intelligent applications.

## Architecture

- `apps/desktop` — Tauri desktop engineering workspace.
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

## Development Requirements

- Node.js 24
- pnpm 11
- Rust stable
- Python 3.13
- uv

Docker is not required.

## Desktop Development

From the repository root:

    pnpm install
    pnpm desktop:dev

Type checking:

    pnpm desktop:typecheck

Frontend production build:

    pnpm desktop:web:build

Native build:

    pnpm desktop:build

## Core Development

    cd services/core

    uv python install 3.13
    uv python pin 3.13
    uv sync --all-groups

Start Core:

    uv run foundry-core

Health endpoint:

    http://127.0.0.1:8765/api/v1/health

API documentation:

    http://127.0.0.1:8765/docs

## Core Testing

From services/core:

    uv run ruff check .
    uv run ruff format --check .
    uv run mypy
    uv run pytest
    uv build

## Rust Validation

From apps/desktop/src-tauri:

    cargo fmt --all -- --check
    cargo clippy --all-targets --all-features -- -D warnings
    cargo test

## Product Principles

- Personal-first.
- Local-first.
- Production-oriented.
- Modular without premature abstraction.
- Strong engineering and security practices.
- Independent applications must not depend on Foundry to operate.

## Current Milestone

FND-001 — Engineering Foundation and Hardening.