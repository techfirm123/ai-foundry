# AI Foundry

**Build anything. Understand everything.**

AI Foundry is a personal, local-first AI engineering platform for
understanding, experimenting with and building intelligent applications.

## Architecture

The repository currently contains two implementation generations.

### New architecture

- `apps/web` — React and TypeScript browser application.
- `services/runtime` — Java and Spring Boot local runtime.

### Legacy reference architecture

- `apps/desktop` — Original Tauri desktop application.
- `services/core` — Original Python AI runtime.

Legacy components are preserved during the architectural transition.

## Technology

### New runtime

- Java 21
- Spring Boot 4.2.1
- Gradle 9.9
- React 19
- TypeScript
- Vite 7
- pnpm 11
- SQLite (planned)
- Ollama (planned)

## Requirements

- Node.js 24
- pnpm 11
- Java 21
- Gradle 9.9

Docker is not required.

## New Architecture Development

Install frontend dependencies from the repository root:

    pnpm install

Start the React development server:

    pnpm web:dev

Start the Java runtime:

    pnpm runtime:bootRun

The frontend development server runs at:

    http://127.0.0.1:5173

The Java runtime runs at:

    http://127.0.0.1:8080

Health endpoint:

    http://127.0.0.1:8080/api/v1/health

The Vite development server proxies API requests to Spring Boot.

## Frontend Validation

    pnpm web:typecheck
    pnpm web:build

## Backend Validation

    pnpm runtime:test

## Production Build

    pnpm runtime:build

The resulting executable JAR contains the Java runtime and
the compiled React frontend.

Run it using:

    java -jar services/runtime/build/libs/foundry-runtime.jar

Open:

    http://127.0.0.1:8080

Node.js and pnpm are not required to run the production JAR.

## Product Principles

- Personal-first.
- Local-first.
- Offline-capable.
- Production-quality engineering.
- Explicit security boundaries.
- Modular architecture.
- Independent applications must not depend on Foundry to operate.

## Current Roadmap

- FND-005 — Java browser-based local runtime foundation.
- FND-006 — Model Runtime and Model Laboratory.
- FND-007 — Agent Runtime and migration.
- FND-008 — Tools, permissions and approvals.
- FND-009 — Context and Memory.
- FND-010 — Workflow and Multi-Agent Orchestration.
- FND-011 — MCP and Integrations.
- FND-012 — Application Foundry.
- FND-013 — Distribution and remote runtimes.
