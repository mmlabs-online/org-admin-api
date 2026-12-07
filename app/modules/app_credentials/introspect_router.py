"""Credential introspection for mail-service — R3 class 4 (a), `credentials:introspect` key
(USR-45, ADR-0031).

Server-to-server only: no CORS, per-IP limit before auth, a failed-auth bucket, then a per-key
limit. The body is read by hand after auth. The token is never logged or echoed (R11).
"""

from fastapi import APIRouter, Request, Response

from app.api.deps import SessionDep
from app.core.rate_limit import enforce_subject_limit, rate_limit
from app.modules.app_credentials.deps import IntrospectCredentialDep
from app.modules.app_credentials.schemas import CredentialIntrospect, CredentialIntrospection
from app.modules.app_credentials.service import AppCredentialService
from app.modules.releases.body import inline_schema, read_json_body

router = APIRouter(prefix="/app-credentials", tags=["app-credentials"])


@router.post(
    "/introspect",
    response_model=CredentialIntrospection,
    response_model_exclude_none=True,
    dependencies=[rate_limit("credential_introspect")],
    summary="Is this an active mail:send key? (mail-service only)",
    description=(
        "Needs a `credentials:introspect` app credential of the `mail-service` app. Answers 200 "
        "`{active: true, app_key, scope}` for an active `mail:send` key of an active app, and "
        "the single body `{active: false}` for anything else, never a reason. "
        "Server-to-server only, no CORS; never cached."
    ),
    responses={
        401: {"description": "Missing or invalid app credential"},
        403: {"description": "app_credential_mismatch, app_credential_scope or app_disabled"},
        411: {"description": "Content-Length required"},
        413: {"description": "Body too large"},
        415: {"description": "Content-Type must be application/json"},
        422: {"description": "Invalid body (details have no values)"},
        429: {"description": "Rate limited"},
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": inline_schema(CredentialIntrospect)}},
        }
    },
)
async def introspect_credential(
    request: Request,
    response: Response,
    session: SessionDep,
    caller: IntrospectCredentialDep,
) -> CredentialIntrospection:
    enforce_subject_limit(request, "credential_introspect_key", caller.key_id)
    body = await read_json_body(request, CredentialIntrospect, cap=1024, timeout_s=5)
    response.headers["Cache-Control"] = "no-store"
    result = await AppCredentialService(session).introspect(caller, body.token)
    if result is None:
        return CredentialIntrospection(active=False)
    return CredentialIntrospection(active=True, app_key=result.app_key, scope=result.scope)
