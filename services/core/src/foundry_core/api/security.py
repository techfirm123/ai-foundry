"""Authentication middleware for the local runtime API."""

import hmac

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class RuntimeAuthenticationMiddleware:
    """Protect runtime API endpoints with a bearer token."""

    def __init__(
        self,
        app: ASGIApp,
        token: str | None,
    ) -> None:
        self.app = app
        self.token = token

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        """Validate authentication before forwarding an API request."""

        if scope["type"] != "http" or self.token is None:
            await self.app(scope, receive, send)
            return

        path = scope["path"]

        if path != "/api/v1" and not path.startswith("/api/v1/"):
            await self.app(scope, receive, send)
            return

        authorization = Headers(scope=scope).get("authorization")

        if authorization is None:
            authorized = False
        else:
            scheme, separator, supplied_token = authorization.partition(" ")

            authorized = (
                bool(separator)
                and scheme.casefold() == "bearer"
                and hmac.compare_digest(
                    supplied_token.encode("utf-8"),
                    self.token.encode("utf-8"),
                )
            )

        if not authorized:
            response = JSONResponse(
                status_code=401,
                content={"detail": "Unauthorized"},
                headers={"WWW-Authenticate": "Bearer"},
            )

            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)
