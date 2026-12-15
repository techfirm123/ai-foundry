# AI Foundry — Architecture Overview

## 1. System Components

### Foundry Desktop

Technology:
- Tauri 2
- Rust
- React
- TypeScript

Responsibilities:
- Engineering workspace UI
- Desktop configuration
- Core process lifecycle
- Desktop-native capabilities

### Foundry Core

Technology:
- Python 3.13
- FastAPI
- Pydantic
- Uvicorn

Responsibilities:
- Model execution
- Agent runtime
- Context and memory
- Tool execution
- Workflow orchestration
- Execution observability

### Persistence

SQLite will be introduced when persistent application state is needed.

Database access will remain behind repository boundaries.

### Model Providers

Initial provider:
- Ollama

Future providers:
- OpenAI
- Anthropic
- Additional local and cloud providers

## 2. Communication

Desktop and Core communicate over localhost HTTP.

Server-Sent Events will be used for inference streaming.

Core binds exclusively to 127.0.0.1.

Desktop-Core authentication and process lifecycle
will be implemented in FND-002.

## 3. Architectural Boundaries

- API routes must not contain business logic.
- Domain logic must not depend on FastAPI.
- Provider implementations must remain replaceable.
- Persistence must remain isolated from domain logic.
- Tool execution must have explicit security boundaries.
- Independent applications must not depend on Foundry's runtime.

## 4. Security

- Core binds to loopback only.
- Desktop WebView uses a restrictive Content Security Policy.
- Secrets must never be committed.
- External tool execution requires explicit permissions.
- Desktop-Core authentication is implemented in FND-002.

## 5. Runtime

Development:
- Vite development server.
- Tauri development process.
- Independently launched FastAPI service.

Production:
- Packaged Tauri desktop application.
- Separately packaged Core executable managed by Desktop.

## 6. Implementation Status

FND-001:
- Desktop foundation.
- Core foundation.
- Typed configuration.
- Structured logging.
- Health API.
- Automated tests.
- Development and build tooling.

FND-002:
- Desktop-Core process lifecycle.
- Authentication.
- Health monitoring.
- Graceful shutdown.