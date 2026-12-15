"""Foundry Core command-line entry point."""

import uvicorn

from foundry_core.config.settings import get_settings


def main() -> None:
    """Start the Foundry Core HTTP server."""

    settings = get_settings()

    uvicorn.run(
        "foundry_core.main:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        log_config=None,
        access_log=False,
    )


if __name__ == "__main__":
    main()
