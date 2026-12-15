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
- Application configuration
- Core process lifecycle
- Desktop-native capabilities

### Foundry Core

Technology:
- Python 3.13
- FastAPI
- Pydantic

Responsibilities:
- Model execution
- Agent runtime
- Context and memory
- Tool execution
- Workflow orchestration
- Observability

### Persistence

SQLite will be introduced when persistent application state is needed.

Database access will remain behind repository and application boundaries.

### Model Providers

Initial provider:
- Ollama

Future providers:
- OpenAI
- Anthropic
- Additional local and cloud providers

## 2. Communication

Desktop and Core will communicate over authenticated localhost HTTP.

Server-Sent Events will be used for streaming responses.

Core will bind exclusively to loopback.

## 3. Architectural Boundaries

- API routes must not contain business logic.
- Domain logic must not depend on FastAPI.
- Provider implementations must remain replaceable.
- Persistence must remain isolated from domain logic.
- Tool execution must have explicit security boundaries.
- Independent applications must not depend on Foundry's runtime.

## 4. Initial Runtime

Development:
- Vite development server.
- Tauri development process.
- Independently launched FastAPI service.

Production:
- Packaged Tauri desktop application.
- Separately packaged Core executable managed by Desktop.

Production process management will be implemented in FND-002.

## 5. Current Implementation Status

FND-001:
- Desktop foundation.
- Core foundation.
- API health endpoint.
- Initial automated tests.