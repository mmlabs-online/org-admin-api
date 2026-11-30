"""Domain errors and the shared JSON error envelope.

Services raise `AppError` subclasses; the handlers below turn them into
`{"error": {"code": ..., "message": ..., "details": ...}}` responses.
"""

import logging
import os
import re
import traceback
from datetime import datetime
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import DBAPIError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.etag import version_etag

logger = logging.getLogger(__name__)


class AppError(Exception):
    status_code: int = status.HTTP_400_BAD_REQUEST
    code: str = "bad_request"

    def __init__(
        self, message: str, details: Any = None, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details
        self.headers = headers


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"


class UnprocessableError(AppError):
    """A well-formed request the data refuses; `details` = `[{"field", "reason"}]`, no values.

    Exception: a detail may carry a catalog `key` that already passed format validation (the
    unknown permission keys of a role PUT); never a free-form or secret value.
    """

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "unprocessable"


class UnauthorizedError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "unauthorized"


class PermissionDeniedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "permission_denied"


class AdminWildcardRequiredError(PermissionDeniedError):
    """The action needs `admin:*` on top of the route permission (ADM-002b)."""

    code = "admin_wildcard_required"

    def __init__(self) -> None:
        super().__init__("Requires admin:*", details={"required": "admin:*"})


class SelfAssignmentForbiddenError(PermissionDeniedError):
    code = "self_assignment_forbidden"


class SelfStatusChangeForbiddenError(PermissionDeniedError):
    code = "self_status_change_forbidden"


class SelfSessionChangeForbiddenError(PermissionDeniedError):
    code = "self_session_change_forbidden"


class LastSuperAdminError(ConflictError):
    code = "last_super_admin"


class AppKeyTakenError(ConflictError):
    code = "app_key_taken"

    def __init__(self) -> None:
        super().__init__(
            "App key is already taken",
            details=[{"field": "key", "reason": "app_key_taken"}],
        )


# Guard refusals of a privileged write, audited with `outcome=denied` (ADM-004b).
DENIED_ERRORS = (
    AdminWildcardRequiredError,
    SelfAssignmentForbiddenError,
    SelfStatusChangeForbiddenError,
    SelfSessionChangeForbiddenError,
    LastSuperAdminError,
)


class RoleHasAssignmentsError(ConflictError):
    code = "role_has_assignments"


class OrgHasAssignmentsError(ConflictError):
    code = "org_has_assignments"


class OrgHasEntitlementsError(ConflictError):
    code = "org_has_entitlements"


class RateLimitedError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"

    def __init__(self, retry_after: int) -> None:
        super().__init__(
            "Too many requests",
            details={"retry_after": retry_after},
            headers={"Retry-After": str(retry_after)},
        )


class LengthRequiredError(AppError):
    status_code = status.HTTP_411_LENGTH_REQUIRED
    code = "length_required"


class PayloadTooLargeError(AppError):
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    code = "payload_too_large"


class UnsupportedMediaTypeError(AppError):
    status_code = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    code = "unsupported_media_type"


class ServiceUnavailableError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "service_unavailable"


class PreconditionFailedError(AppError):
    """A stale `If-Match` (ADM-024); the response carries the current `ETag`."""

    status_code = status.HTTP_412_PRECONDITION_FAILED
    code = "precondition_failed"

    def __init__(self, current: datetime) -> None:
        super().__init__(
            "Resource was modified; re-fetch and retry",
            headers={"ETag": version_etag(current)},
        )


class ErrorBody(BaseModel):
    """The error object of every non-2xx JSON response."""

    code: str = Field(
        description=(
            "Machine-readable code, e.g. validation_error, unprocessable, not_found, conflict,"
            " unauthorized, permission_denied, precondition_failed, length_required,"
            " payload_too_large, unsupported_media_type, rate_limited, service_unavailable,"
            " internal_error."
        )
    )
    message: str
    details: Any = Field(
        description=(
            "Always present. A list for validation_error and unprocessable, an object for"
            " rate_limited and permission_denied, otherwise null."
        )
    )


class ErrorEnvelope(BaseModel):
    """R6: `{"error": {"code", "message", "details"}}`."""

    error: ErrorBody


def _envelope(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details}}


async def _app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):  # pragma: no cover
        raise exc
    return JSONResponse(
        status_code=exc.status_code,
        content=_envelope(exc.code, exc.message, exc.details),
        headers=exc.headers,
    )


async def _validation_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # pragma: no cover
        raise exc
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content=_envelope(
            "validation_error",
            "Request validation failed",
            # Never echo submitted values (`input`, `ctx`): they may hold passwords or emails.
            jsonable_encoder(
                [{"type": e["type"], "loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
            ),
        ),
    )


_HTTP_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "permission_denied",
    404: "not_found",
    405: "method_not_allowed",
    406: "not_acceptable",
    411: "length_required",
    412: "precondition_failed",
    413: "payload_too_large",
    415: "unsupported_media_type",
    429: "rate_limited",
    500: "internal_error",
    503: "service_unavailable",
}


async def _http_exception_handler(_: Request, exc: Exception) -> Response:
    """Framework errors (unknown path, 405, ...) in the R6 envelope; never echoes `exc.detail`."""
    if not isinstance(exc, StarletteHTTPException):  # pragma: no cover
        raise exc
    status_code = exc.status_code
    if status_code in {204, 304}:
        return Response(status_code=status_code, headers=exc.headers)
    try:
        message = HTTPStatus(status_code).phrase
    except ValueError:
        message = "HTTP error"
    return JSONResponse(
        status_code=status_code,
        content=_envelope(_HTTP_CODES.get(status_code, "http_error"), message, None),
        headers=exc.headers,
    )


INTERNAL_ERROR_MESSAGE = "Internal Server Error"

_SQLSTATE_RE = re.compile(r"^[0-9A-Z]{5}$")
_CONSTRAINT_RE = re.compile(r"^[A-Za-z0-9_]{1,63}$")


def _exception_chain(exc: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen and len(chain) < 8:
        seen.add(id(current))
        chain.append(current)
        orig = current.orig if isinstance(current, DBAPIError) else None
        if isinstance(orig, BaseException):
            current = orig  # the driver error; its own `__cause__` holds constraint details
        elif current.__cause__ is not None:
            current = current.__cause__
        elif not current.__suppress_context__:
            current = current.__context__
        else:
            current = None
    return chain[:8]


def _db_fields(exc: BaseException) -> tuple[str | None, str | None]:
    sqlstate: str | None = None
    constraint: str | None = None
    for item in _exception_chain(exc):
        value = getattr(item, "sqlstate", None)
        if sqlstate is None and isinstance(value, str) and _SQLSTATE_RE.match(value):
            sqlstate = value
        name = getattr(item, "constraint_name", None)
        if constraint is None and isinstance(name, str) and _CONSTRAINT_RE.match(name):
            constraint = name
    return sqlstate, constraint


def _frames(exc: BaseException) -> str:
    """`file:line in function` only: no source text, locals or message (they may hold input)."""
    frames = traceback.extract_tb(exc.__traceback__)[-30:]
    return " | ".join(f"{os.path.basename(f.filename)}:{f.lineno} in {f.name}" for f in frames)


def _log_unhandled(scope: Scope, exc: Exception) -> None:
    """One line, never `str(exc)`, SQL, parameters, query string, headers or body (R5, R11)."""
    sqlstate, constraint = _db_fields(exc)
    logger.error(
        "unhandled_exception request_id=%s method=%s route=%s exc_type=%s chain=%s"
        " sqlstate=%s constraint=%s frames=%s",
        scope.get("state", {}).get("request_id", "-"),
        scope.get("method", "-"),
        getattr(scope.get("route"), "path_format", None) or "-",
        type(exc).__qualname__,
        "<".join(type(e).__qualname__ for e in _exception_chain(exc)),
        sqlstate or "-",
        constraint or "-",
        _frames(exc),
    )


class UnhandledErrorMiddleware:
    """Innermost middleware: an unexpected exception becomes the R6 500 envelope (ADM-048).

    Sits inside CORS and the request id so the 500 carries both. Catches `Exception` only
    (`CancelledError` passes); an error after the response started is re-raised.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def _send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, _send)
        except Exception as exc:
            _log_unhandled(scope, exc)
            if started:
                raise
            response = JSONResponse(
                status_code=500, content=_envelope("internal_error", INTERNAL_ERROR_MESSAGE)
            )
            await response(scope, receive, send)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
