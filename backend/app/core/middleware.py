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


# Stage 7: headers for a public deployment. The API serves JSON, PDFs and archives, never pages,
# so its CSP forbids everything; the SPA's own CSP is set by Caddy (infra/Caddyfile).
_SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),  # share tokens live in URLs
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=()"),
)
_API_CSP = (
    b"content-security-policy",
    b"default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
)
_HSTS = (b"strict-transport-security", b"max-age=31536000; includeSubDomains")
_NO_STORE = (b"cache-control", b"no-store")
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")  # development only; they load Swagger's assets


class SecurityHeadersMiddleware:
    """Add security headers to every HTTP response, without overriding ones a route set."""

    def __init__(self, app: ASGIApp, *, hsts: bool) -> None:
        self.app = app
        self.hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]
        extra = list(_SECURITY_HEADERS)
        if not path.startswith(_DOCS_PATHS):
            extra.append(_API_CSP)
        if self.hsts:
            extra.append(_HSTS)
        extra.append(_NO_STORE)  # personal data: no shared cache keeps it unless a route says so

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {bytes(name).lower() for name, _ in headers}
                headers += [(n, v) for n, v in extra if n not in present]
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_wrapper)


# Stage 7 (Slice 4): a deployment with DEMO_MODE=true serves stored Studies and spends nothing.
_DEMO_ALLOWED_WRITES = frozenset({"/api/v1/auth/login", "/api/v1/auth/logout"})
_DEMO_BODY = (
    b'{"error": {"code": "demo_mode", "message": "This deployment is in no-spend demo mode: it '
    b'shows stored Studies only. Uploads, approvals, runs and model calls are switched off."}}'
)


class DemoModeMiddleware:
    """Refuse every state-changing request except logging in and out (HTTP 503)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] in {"GET", "HEAD", "OPTIONS"}
            or scope["path"] in _DEMO_ALLOWED_WRITES
        ):
            await self.app(scope, receive, send)
            return
        await send(
            {
                "type": "http.response.start",
                "status": 503,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(_DEMO_BODY)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": _DEMO_BODY})
