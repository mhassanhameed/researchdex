"""Request correlation, access logging and HTTP metrics as one pure-ASGI middleware.

Pure ASGI (instead of Starlette's BaseHTTPMiddleware) because BaseHTTPMiddleware
buffers responses and breaks streaming bodies, and we stream a lot (SSE chat,
large exports). WebSocket and lifespan traffic pass straight through.
"""

from __future__ import annotations

import re
import time
import uuid
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import bind_context, clear_context, get_logger
from app.core.metrics import (
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_IN_FLIGHT,
    HTTP_REQUESTS_TOTAL,
)

REQUEST_ID_HEADER = "x-request-id"
# Accept a caller-supplied id only if it is short and harmless (no log injection).
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
# Probes and scrapes would drown the access log; we still count them in metrics.
_QUIET_PATHS = frozenset({"/health/live", "/health/ready", "/metrics"})

logger = get_logger("researchdex.access")


def _incoming_request_id(scope: Scope) -> str:
    for name, value in scope.get("headers", []):
        if name == REQUEST_ID_HEADER.encode():
            candidate: str = bytes(value).decode("latin-1")
            if _SAFE_REQUEST_ID.match(candidate):
                return candidate
    return uuid.uuid4().hex


def _loggable(path: str) -> str:
    """The path as logged: share tokens are secrets and never reach a log line."""
    prefix = "/api/v1/shared/"
    return prefix + "<token>" if path.startswith(prefix) else path


def _route_template(scope: Scope) -> str:
    route: Any = scope.get("route")
    path = getattr(route, "path", None)
    return path if isinstance(path, str) else "unmatched"


class RequestContextMiddleware:
    """Assign `X-Request-ID`, bind it to logs, time the request, record metrics."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _incoming_request_id(scope)
        method: str = scope["method"]
        path: str = _loggable(scope["path"])
        status_code = 500
        start = time.perf_counter()

        # Expose to handlers as `request.state.request_id` (used by the error envelope).
        scope.setdefault("state", {})["request_id"] = request_id
        clear_context()
        bind_context(request_id=request_id)

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                headers = list(message.get("headers", []))
                headers.append((REQUEST_ID_HEADER.encode(), request_id.encode()))
                message["headers"] = headers
            await send(message)

        HTTP_REQUESTS_IN_FLIGHT.inc()
        try:
            # Unhandled exceptions propagate to Starlette's ServerErrorMiddleware, whose
            # handler (app.core.errors) logs the traceback; we still record a 500 below.
            await self.app(scope, receive, send_wrapper)
        finally:
            HTTP_REQUESTS_IN_FLIGHT.dec()
            elapsed = time.perf_counter() - start
            route = _route_template(scope)
            HTTP_REQUESTS_TOTAL.labels(method, route, str(status_code)).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(method, route).observe(elapsed)
            if path not in _QUIET_PATHS:
                logger.info(
                    "http_request",
                    method=method,
                    path=path,
                    route=route,
                    status=status_code,
                    duration_ms=round(elapsed * 1000, 2),
                )
            clear_context()
