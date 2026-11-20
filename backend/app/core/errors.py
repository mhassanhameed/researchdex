"""One error envelope for every failing HTTP response.

Every error the API returns has the same JSON shape, so the frontend needs a single
error handler:

    {"error": {"code": "not_found", "message": "...", "request_id": "...", "details": ...}}

Domain code raises `AppError` subclasses (never bare HTTPException) so status codes
and machine-readable codes stay consistent across all three tracks.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger

logger = get_logger(__name__)


class AppError(Exception):
    """Base class for expected, user-facing errors raised by domain code."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    code: str = "bad_request"

    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class AuthenticationError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "unauthorized"


class CsrfError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "csrf_failed"


class ForbiddenError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "forbidden"


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"


class PayloadTooLargeError(AppError):
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    code = "payload_too_large"


class UnsupportedMediaError(AppError):
    status_code = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    code = "unsupported_media_type"


class BudgetExceededError(AppError):
    status_code = status.HTTP_402_PAYMENT_REQUIRED
    code = "llm_budget_exceeded"


class RateLimitedError(AppError):
    """Too many requests in a window, or a daily quota is used up. Sends `Retry-After`."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"

    def __init__(self, message: str, *, retry_after_s: int, details: Any = None) -> None:
        super().__init__(message, details=details)
        self.retry_after_s = max(1, int(retry_after_s))


class QuotaExceededError(RateLimitedError):
    code = "quota_exceeded"


class ServiceUnavailableError(AppError):
    """A guard the request needs is down, so the request is refused (fail closed)."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "service_unavailable"


class UpstreamError(AppError):
    """A model provider, sandbox or other dependency failed."""

    status_code = status.HTTP_502_BAD_GATEWAY
    code = "upstream_error"


def _request_id(request: Request) -> str | None:
    # Stored on request.state by RequestContextMiddleware (generated or caller-supplied).
    value = getattr(request.state, "request_id", None)
    return value if isinstance(value, str) else None


def _envelope(
    request: Request, *, status_code: int, code: str, message: str, details: Any = None
) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {"code": code, "message": message, "request_id": _request_id(request)}
    }
    if details is not None:
        body["error"]["details"] = jsonable_encoder(details)
    return JSONResponse(status_code=status_code, content=body)


async def _handle_app_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101  (narrowing for mypy)
    logger.info("app_error", code=exc.code, status=exc.status_code, message=exc.message)
    response = _envelope(
        request,
        status_code=exc.status_code,
        code=exc.code,
        message=exc.message,
        details=exc.details,
    )
    if isinstance(exc, RateLimitedError):
        response.headers["Retry-After"] = str(exc.retry_after_s)
    return response


async def _handle_http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101
    code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
    return _envelope(request, status_code=exc.status_code, code=code, message=str(exc.detail))


async def _handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    return _envelope(
        request,
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        code="validation_error",
        message="Request failed validation.",
        # `input` is dropped: it would send a rejected password back in the response.
        details=[{k: v for k, v in error.items() if k != "input"} for error in exc.errors()],
    )


async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    # Runs outside RequestContextMiddleware, so re-attach the request id explicitly.
    logger.exception(
        "unhandled_exception", error_type=type(exc).__name__, request_id=_request_id(request)
    )
    return _envelope(
        request,
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        code="internal_error",
        message="An unexpected error occurred.",  # never echo internals to clients
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _handle_app_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(Exception, _handle_unexpected)
