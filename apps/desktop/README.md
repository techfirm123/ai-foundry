# AI Foundry Desktop

The desktop engineering workspace for AI Foundry.

## Technology

- Tauri 2
- Rust
- React
- TypeScript
- Vite

## Responsibilities

- AI engineering workspace UI
- Model Laboratory interface
- Agent Laboratory interface
- Context and memory interface
- Workflow and observability interface
- Foundry Core process management

## Development

From the repository root:

    pnpm install
    pnpm desktop:dev

## Type checking

    pnpm desktop:typecheck

## Frontend build

    pnpm desktop:web:build

## Native application build

    pnpm desktop:build

## Architecture

The desktop application owns the user interface and native desktop
integration.

AI execution and domain logic belong in Foundry Core.