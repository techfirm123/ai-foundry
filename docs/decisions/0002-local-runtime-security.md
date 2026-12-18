# ADR-0002: Local Runtime Security

- Status: Accepted
- Date: 2026-12-15

## Context

AI Foundry is primarily a personal local-first engineering platform.

Foundry Core provides AI execution capabilities and may eventually
execute tools, access repositories and interact with external services.

The runtime must not be unintentionally exposed to other machines.

## Decisions

1. Core binds exclusively to 127.0.0.1.
2. Desktop WebView uses a restrictive Content Security Policy.
3. The production CSP does not allow unrestricted inline scripts
   or external resource loading.
4. Desktop-Core communication requires authentication.
5. Credentials must not be committed to Git.
6. Tool execution requires explicit permission boundaries.

## Implementation

FND-001:

- Loopback-only Core configuration.
- Desktop Content Security Policy.
- Environment-based configuration.

FND-002:

- Per-launch authentication.
- Managed process lifecycle.
- Health monitoring.
- Graceful shutdown.

Future milestones:

- Tool permissions.
- Execution sandboxing.
- Audit events.

## Consequences

The runtime remains local-first.

Desktop and Core remain independently executable.

External access requires an intentional future architectural decision.
