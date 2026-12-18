# ADR-0003: Transition to Java Browser-Based Local Runtime

- Status: Accepted
- Date: 2026-12-18

## Context

The original architecture used Tauri, Rust and Python.

The platform requires a more direct foundation for developing
and executing intelligent applications.

A local Java application serving a browser interface provides
a simpler runtime boundary and a straightforward path to
native packaging using jpackage.

## Decision

Transition the primary application architecture to:

- Java 21.
- Spring Boot 4.2.1.
- Spring AI 2.1.1 (FND-006).
- Gradle 9.9.
- React 19.
- TypeScript.
- Vite 7.
- pnpm 11.
- SQLite.
- Ollama.

The Java runtime serves the React application and its APIs
through a single localhost HTTP origin.

## Deployment

During development:

- Vite serves the frontend.
- Spring Boot serves backend APIs.
- Vite proxies API requests.

In production:

- Vite builds static frontend assets.
- Gradle packages those assets into the Java application.
- Spring Boot serves the frontend and APIs.
- Node.js is not required at runtime.

## Legacy Preservation

The original Tauri and Python implementation remains intact.

Existing databases and application data must be preserved.

Migration must be validated before any legacy component
or data is retired.

## Consequences

Positive:

- Unified Java application runtime.
- Simpler application packaging.
- No production CORS requirement.
- Browser-based development experience.
- Clear migration path toward independent applications.

Trade-offs:

- Browser security must be carefully designed.
- Local HTTP services introduce browser-origin risks.
- Java runtime packaging increases distribution responsibilities.
- Desktop lifecycle management remains necessary.

## Security

Loopback binding is established in FND-005A.

Browser-origin protection and authenticated sessions
are implemented in FND-005B.

## Future

Native application packaging will use jpackage
with a bundled Java runtime in FND-005E.
