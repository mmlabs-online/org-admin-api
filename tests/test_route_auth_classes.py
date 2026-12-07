"""Every route belongs to exactly one auth class (R3, ADR-0008): deny by default.

A new route fails `test_every_route_is_classified` until it is either guarded with
`current_admin` + `require_permission` or added to an explicit allow-list below
(public, cookie, or the self-scoped Bearer list of the ADR-0008 USR-11 amendment).
"""

import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, iter_route_contexts
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.main import create_app
from app.modules.admin_auth.deps import RequirePermission
from app.modules.admin_auth.route_classes import (
    BearerRouteMatcher,
    dependant_calls,
    is_bearer_dependant,
)
from app.modules.app_credentials.deps import AppCredentialAuth
from app.modules.deployer_credentials.codec import new_credential as new_deployer_key
from app.modules.deployer_credentials.deps import current_deployer
from app.modules.rbac.schemas import AdminOriginsSet
from app.modules.rbac.service import AppService
from tests.admin_auth_factories import bearer, make_staff, mint
from tests.app_credential_factories import make_credential
from tests.auth_factories import auth_headers, make_device, make_login_app
from tests.conftest import MakeClient
from tests.rbac_factories import make_app

V1 = "/api/v1"
PUBLIC = {
    ("GET", "/healthz"),
    ("GET", "/readyz"),
    ("GET", "/.well-known/jwks.json"),
    ("GET", f"{V1}/apps/{{key}}/roles"),
    ("POST", f"{V1}/auth/signup"),
    ("POST", f"{V1}/auth/login"),
    ("POST", f"{V1}/auth/verify-email"),
    ("POST", f"{V1}/auth/password/forgot"),
    ("POST", f"{V1}/auth/password/reset"),
}
COOKIE = {
    ("POST", f"{V1}/auth/logout"),
    ("POST", f"{V1}/auth/token"),
    ("POST", f"{V1}/auth/apps/{{key}}/join"),
    ("POST", f"{V1}/auth/verify-email/resend"),
    ("GET", f"{V1}/auth/accounts"),
    ("POST", f"{V1}/auth/orgs"),
    ("GET", f"{V1}/auth/orgs"),
    ("POST", f"{V1}/auth/bug-reports"),
    ("POST", f"{V1}/auth/profile"),
    ("POST", f"{V1}/auth/bug-reports/{{report_id}}/attachments"),
    ("POST", f"{V1}/auth/orgs/{{org_id}}/invitations"),
    ("POST", f"{V1}/auth/invitations/accept"),
    ("POST", f"{V1}/auth/orgs/{{org_id}}/members/{{user_id}}/remove"),
}
# App credential (R3 class 4 (a), ADR-0016, ADR-0021, ADR-0022): route -> the scopes it accepts.
MANIFEST = f"{V1}/apps/{{key}}/manifest"
RELEASE_WRITE = f"{V1}/apps/{{key}}/releases/{{environment}}/{{version}}"
ORG_MEMBERS = f"{V1}/apps/{{key}}/orgs/{{org_id}}/members"
ORG_INVITATIONS = f"{V1}/apps/{{key}}/orgs/{{org_id}}/invitations"
USAGE_READ = f"{V1}/apps/{{key}}/usage/users/{{user_id}}"
USAGE_CONSUME = f"{V1}/apps/{{key}}/usage/consume"
USAGE_SETTLE = f"{V1}/apps/{{key}}/usage/settle"
USAGE_REFUND = f"{V1}/apps/{{key}}/usage/refund"
INTROSPECT = f"{V1}/app-credentials/introspect"  # USR-45, ADR-0031: mail-service only, no {key}
APP_CREDENTIAL: dict[tuple[str, str], frozenset[str]] = {
    ("PUT", MANIFEST): frozenset({"manifest"}),
    ("PUT", RELEASE_WRITE): frozenset({"releases"}),
    ("GET", ORG_MEMBERS): frozenset({"org-members:read"}),
    ("GET", ORG_INVITATIONS): frozenset({"org-members:read"}),
    ("GET", USAGE_READ): frozenset({"usage:read", "usage:write"}),
    ("POST", USAGE_CONSUME): frozenset({"usage:write"}),
    ("POST", USAGE_SETTLE): frozenset({"usage:write"}),
    ("POST", USAGE_REFUND): frozenset({"usage:write"}),
    ("POST", INTROSPECT): frozenset({"credentials:introspect"}),
}
APP_CREDENTIAL_ROUTES = set(APP_CREDENTIAL)
# Deployer credential (R3 class 4 (b), ADR-0021): exactly one route (ADM-036).
DEPLOY_REPORT = f"{V1}/apps/{{key}}/releases/{{environment}}/{{version}}/deployment"
DEPLOYER_CREDENTIAL: set[tuple[str, str]] = {("PUT", DEPLOY_REPORT)}
DOCS = {"/openapi.json", "/docs", "/docs/oauth2-redirect"}  # Starlette routes, no dependant

BEARER = {
    ("GET", f"{V1}/organizations"): "admin:organizations:read",
    ("POST", f"{V1}/organizations"): "admin:organizations:write",
    ("GET", f"{V1}/organizations/{{org_id}}"): "admin:organizations:read",
    ("PATCH", f"{V1}/organizations/{{org_id}}"): "admin:organizations:write",
    ("DELETE", f"{V1}/organizations/{{org_id}}"): "admin:organizations:write",
    ("GET", f"{V1}/organizations/{{org_id}}/members"): "admin:users:read",
    ("GET", f"{V1}/organizations/{{org_id}}/invitations"): "admin:organizations:read",
    ("DELETE", f"{V1}/organizations/{{org_id}}/invitations/{{invitation_id}}"): (
        "admin:organizations:write"
    ),
    ("GET", f"{V1}/stats/dashboard"): "admin:stats:read",
    ("GET", f"{V1}/organizations/{{org_id}}/entitlements"): "admin:entitlements:read",
    ("POST", f"{V1}/organizations/{{org_id}}/entitlements"): "admin:entitlements:write",
    ("GET", f"{V1}/organizations/{{org_id}}/entitlements/{{entitlement_id}}"): (
        "admin:entitlements:read"
    ),
    ("PATCH", f"{V1}/organizations/{{org_id}}/entitlements/{{entitlement_id}}"): (
        "admin:entitlements:write"
    ),
    ("DELETE", f"{V1}/organizations/{{org_id}}/entitlements/{{entitlement_id}}"): (
        "admin:entitlements:write"
    ),
    ("POST", f"{V1}/deployer-credentials"): "admin:*",
    ("GET", f"{V1}/deployer-credentials"): "admin:*",
    ("DELETE", f"{V1}/deployer-credentials/{{credential_id}}"): "admin:*",
    ("GET", f"{V1}/users"): "admin:users:read",
    ("POST", f"{V1}/users/search"): "admin:users:read",
    ("GET", f"{V1}/users/{{user_id}}"): "admin:users:read",
    ("PATCH", f"{V1}/users/{{user_id}}"): "admin:users:write",
    ("GET", f"{V1}/users/{{user_id}}/sessions"): "admin:*",
    ("DELETE", f"{V1}/users/{{user_id}}/sessions/{{session_id}}"): "admin:*",
    ("DELETE", f"{V1}/users/{{user_id}}/sessions"): "admin:*",
    ("GET", f"{V1}/users/{{user_id}}/role-assignments"): "admin:users:read",
    ("POST", f"{V1}/users/{{user_id}}/role-assignments"): "admin:roles:assign",
    ("DELETE", f"{V1}/users/{{user_id}}/role-assignments/{{assignment_id}}"): "admin:roles:assign",
    ("GET", f"{V1}/apps"): "admin:apps:read",
    ("POST", f"{V1}/apps"): "admin:apps:write",
    ("GET", f"{V1}/apps/{{key}}"): "admin:apps:read",
    ("PATCH", f"{V1}/apps/{{key}}"): "admin:apps:write",
    ("DELETE", f"{V1}/apps/{{key}}"): "admin:apps:write",
    ("GET", f"{V1}/apps/{{key}}/permissions"): "admin:apps:read",
    ("POST", f"{V1}/apps/{{key}}/permissions"): "admin:roles:manage",
    ("PATCH", f"{V1}/apps/{{key}}/permissions/{{permission_id}}"): "admin:roles:manage",
    ("DELETE", f"{V1}/apps/{{key}}/permissions/{{permission_id}}"): "admin:roles:manage",
    ("GET", f"{V1}/apps/{{key}}/role-definitions"): "admin:apps:read",
    ("GET", f"{V1}/apps/{{key}}/role-definitions/{{role_id}}"): "admin:apps:read",
    ("GET", f"{V1}/apps/{{key}}/role-definitions/{{role_id}}/assignments"): "admin:users:read",
    ("POST", f"{V1}/apps/{{key}}/roles"): "admin:roles:manage",
    ("PATCH", f"{V1}/apps/{{key}}/roles/{{role_id}}"): "admin:roles:manage",
    ("DELETE", f"{V1}/apps/{{key}}/roles/{{role_id}}"): "admin:roles:manage",
    ("PUT", f"{V1}/apps/{{key}}/roles/{{role_id}}/permissions"): "admin:roles:manage",
    ("POST", f"{V1}/apps/{{key}}/roles/{{role_id}}/assignment-batches"): "admin:roles:assign",
    ("POST", f"{V1}/apps/{{key}}/credentials"): "admin:apps:write",
    ("GET", f"{V1}/apps/{{key}}/credentials"): "admin:apps:read",
    ("DELETE", f"{V1}/apps/{{key}}/credentials/{{credential_id}}"): "admin:apps:write",
    ("GET", f"{V1}/apps/{{key}}/join-requests"): "admin:users:read",
    ("POST", f"{V1}/apps/{{key}}/join-requests/{{request_id}}/approve"): "admin:roles:assign",
    ("POST", f"{V1}/apps/{{key}}/join-requests/{{request_id}}/reject"): "admin:roles:assign",
    ("GET", f"{V1}/audit-logs"): "admin:audit:read",
    ("GET", f"{V1}/audit-logs/export"): "admin:audit:read",
    ("GET", f"{V1}/audit-logs/{{audit_log_id}}"): "admin:audit:read",
    ("GET", f"{V1}/bug-reports"): "admin:bug-reports:read",
    ("GET", f"{V1}/bug-reports/{{report_id}}"): "admin:bug-reports:read",
    ("PATCH", f"{V1}/bug-reports/{{report_id}}"): "admin:bug-reports:write",
    (
        "GET",
        f"{V1}/bug-reports/{{report_id}}/attachments/{{attachment_id}}/content",
    ): "admin:bug-reports:read",
    ("GET", f"{V1}/releases"): "admin:*",
    ("GET", f"{V1}/releases/live"): "admin:*",
    ("GET", f"{V1}/releases/{{release_id}}"): "admin:*",
    ("DELETE", f"{V1}/releases/{{release_id}}"): "admin:*",
    ("GET", f"{V1}/apps/{{key}}/usage-metrics"): "admin:usage:read",
    ("POST", f"{V1}/apps/{{key}}/usage-metrics"): "admin:usage:write",
    ("GET", f"{V1}/apps/{{key}}/usage-metrics/{{metric_id}}"): "admin:usage:read",
    ("PATCH", f"{V1}/apps/{{key}}/usage-metrics/{{metric_id}}"): "admin:usage:write",
    ("GET", f"{V1}/apps/{{key}}/usage-metrics/{{metric_id}}/overrides"): "admin:usage:read",
    (
        "GET",
        f"{V1}/apps/{{key}}/usage-metrics/{{metric_id}}/overrides/{{user_id}}",
    ): "admin:usage:read",
    (
        "PUT",
        f"{V1}/apps/{{key}}/usage-metrics/{{metric_id}}/overrides/{{user_id}}",
    ): "admin:usage:write",
    (
        "DELETE",
        f"{V1}/apps/{{key}}/usage-metrics/{{metric_id}}/overrides/{{user_id}}",
    ): "admin:usage:write",
    ("GET", f"{V1}/apps/{{key}}/user-usage/{{user_id}}"): "admin:usage:read",
    ("GET", f"{V1}/apps/{{key}}/user-usage/{{user_id}}/periods"): "admin:usage:read",
    ("GET", f"{V1}/apps/{{key}}/user-usage/{{user_id}}/events"): "admin:usage:read",
}
# Bearer, self-scoped, no permission (ADR-0008 USR-11 amendment). GET only, no path/query/body
# input, caller's own data only. Adding an entry needs an ADR-0008 amendment (owner approval).
SELF_SCOPED = {("GET", f"{V1}/me/permissions")}
_PRODUCTION = {
    "app_env": "production",
    "trusted_proxy_cidrs": ["172.18.0.0/16"],
    "argon2_memory_kib": 65536,
    "argon2_time_cost": 3,
}


def _app() -> FastAPI:
    return create_app()  # test settings: every router mounted, docs on


def _api_routes(app: FastAPI) -> dict[tuple[str, str], Dependant]:
    """(method, path) -> dependant of every APIRoute."""
    routes: dict[tuple[str, str], Dependant] = {}
    for ctx in iter_route_contexts(app.routes):
        if not isinstance(ctx.original_route, APIRoute):
            continue
        assert ctx.path is not None and ctx.methods is not None
        for method in ctx.methods:
            routes[(method, ctx.path)] = ctx.dependant
    return routes


def _other_paths(app: FastAPI) -> set[str]:
    return {
        ctx.path
        for ctx in iter_route_contexts(app.routes)
        if not isinstance(ctx.original_route, APIRoute) and ctx.path is not None
    }


def _guard(dependant: Dependant) -> tuple[bool, list[str]]:
    keys = [c.key for c in dependant_calls(dependant) if isinstance(c, RequirePermission)]
    return is_bearer_dependant(dependant), keys


def test_every_route_is_classified() -> None:
    app = _app()
    unclassified = []
    for route, dependant in _api_routes(app).items():
        has_admin, keys = _guard(dependant)
        ok = (
            route in PUBLIC | COOKIE
            or (
                route in APP_CREDENTIAL_ROUTES | DEPLOYER_CREDENTIAL
                and (has_admin, keys) == (False, [])
            )
            or (route in SELF_SCOPED and (has_admin, keys) == (True, []))
            or (
                route not in SELF_SCOPED | APP_CREDENTIAL_ROUTES | DEPLOYER_CREDENTIAL
                and has_admin
                and len(keys) == 1
            )
        )
        if not ok:
            unclassified.append(route)
    assert unclassified == []
    assert _other_paths(app) <= DOCS


def test_bearer_route_permission_map() -> None:
    app = _app()
    routes = _api_routes(app)
    guarded = {
        r for r in routes if r not in PUBLIC | COOKIE | APP_CREDENTIAL_ROUTES | DEPLOYER_CREDENTIAL
    }
    assert guarded == set(BEARER) | SELF_SCOPED
    assert not set(BEARER) & SELF_SCOPED
    paths = app.openapi()["paths"]
    for route, expected in BEARER.items():
        has_admin, keys = _guard(routes[route])
        assert has_admin, route
        assert keys == [expected], route
        method, path = route
        assert paths[path][method.lower()]["x-permission"] == expected, route


def _input_params(dependant: Dependant) -> list[str]:
    """Names of path, query, body, header and cookie params, including sub-dependencies."""
    found = [
        f.name
        for f in (
            *dependant.path_params,
            *dependant.query_params,
            *dependant.body_params,
            *dependant.header_params,
            *dependant.cookie_params,
        )
    ]
    for sub in dependant.dependencies:
        found.extend(_input_params(sub))
    return found


def test_self_scoped_routes_have_no_permission() -> None:
    app = _app()
    routes = _api_routes(app)
    paths = app.openapi()["paths"]
    for route in SELF_SCOPED:
        assert _guard(routes[route]) == (True, []), route
        assert _input_params(routes[route]) == [], route
        method, path = route
        assert "x-permission" not in paths[path][method.lower()], route


def test_self_scoped_allow_list_is_exact() -> None:
    assert {("GET", f"{V1}/me/permissions")} == SELF_SCOPED
    for method, path in SELF_SCOPED:
        assert method == "GET"
        assert "{" not in path
        assert not path.startswith(f"{V1}/auth/")


def test_allow_lists_have_no_stale_entries() -> None:
    app = _app()
    routes = _api_routes(app)
    assert (
        set(routes) >= PUBLIC | COOKIE | SELF_SCOPED | APP_CREDENTIAL_ROUTES | DEPLOYER_CREDENTIAL
    )
    assert _other_paths(app) == DOCS


def test_public_and_cookie_routes_have_no_bearer_guard() -> None:
    routes = _api_routes(_app())
    for route in PUBLIC | COOKIE | APP_CREDENTIAL_ROUTES | DEPLOYER_CREDENTIAL:
        assert _guard(routes[route]) == (False, []), route


def test_app_credential_allow_list_is_exact() -> None:
    routes = _api_routes(_app())
    with_dep: dict[tuple[str, str], AppCredentialAuth] = {}
    for route, dependant in routes.items():
        for call in dependant_calls(dependant):
            if isinstance(call, AppCredentialAuth):
                with_dep[route] = call
    assert {r: frozenset(x.value for x in c.scopes) for r, c in with_dep.items()} == (
        APP_CREDENTIAL
    )
    # The manifest route takes the app lock in auth; the release write defers it to its service,
    # after the body was read, so a slow client never holds `lock_app`.
    assert with_dep[("PUT", MANIFEST)].lock is True
    assert with_dep[("PUT", RELEASE_WRITE)].lock is False
    # Runtime scope (ADR-0025): never the app lock; `authenticate` does a throttled touch.
    assert with_dep[("GET", ORG_MEMBERS)].lock is False
    assert with_dep[("GET", ORG_INVITATIONS)].lock is False
    for route in (
        ("GET", USAGE_READ),
        ("POST", USAGE_CONSUME),
        ("POST", USAGE_SETTLE),
        ("POST", USAGE_REFUND),
    ):
        assert with_dep[route].lock is False  # ADR-0022 §3: runtime scopes never lock
    assert with_dep[("POST", INTROSPECT)].lock is False


def test_mail_send_scope_accepted_nowhere() -> None:
    """ADR-0031 §1: `mail:send` is only ever introspected; no route accepts it."""
    assert all("mail:send" not in scopes for scopes in APP_CREDENTIAL.values())


async def test_mail_send_key_rejected_on_every_route(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    app = await make_app(db_session, "stoktok")
    _, raw = await make_credential(db_session, app, scope="mail:send")
    await db_session.commit()
    for method, path in sorted(APP_CREDENTIAL_ROUTES):
        resp = await _call(client, method, path, bearer(raw))
        assert resp.status_code in (401, 403), (method, path)
        if resp.status_code == 403:
            assert resp.json()["error"]["code"] in (
                "app_credential_scope",
                "app_credential_mismatch",
            ), (method, path)
    for method, path in [*BEARER, *sorted(SELF_SCOPED)]:
        assert (await _call(client, method, path, bearer(raw))).status_code == 401, (method, path)


def test_deployer_credential_allow_list_is_exact() -> None:
    assert {("PUT", DEPLOY_REPORT)} == DEPLOYER_CREDENTIAL
    routes = _api_routes(_app())
    with_dep = {r for r, d in routes.items() if current_deployer in dependant_calls(d)}
    assert with_dep == DEPLOYER_CREDENTIAL


def test_openapi_bearer_scheme() -> None:
    schema = _app().openapi()
    assert schema["components"]["securitySchemes"]["bearerAuth"] == {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
    }
    assert schema["components"]["securitySchemes"]["appCredential"] == {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "mmak",
    }
    assert schema["components"]["securitySchemes"]["deployerCredential"] == {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "mmdk",
    }
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            route = (method.upper(), path)
            if route in DEPLOYER_CREDENTIAL:
                assert operation["security"] == [{"deployerCredential": []}], route
                assert "401" in operation["responses"], route
                assert "403" not in operation["responses"], route
                assert "x-permission" not in operation, route
            elif route in BEARER:
                assert operation["security"] == [{"bearerAuth": []}], route
                assert {"401", "403"} <= set(operation["responses"]), route
            elif route in APP_CREDENTIAL_ROUTES:
                assert operation["security"] == [{"appCredential": []}], route
                assert {"401", "403"} <= set(operation["responses"]), route
                assert "x-permission" not in operation, route
            elif route in SELF_SCOPED:
                assert operation["security"] == [{"bearerAuth": []}], route
                assert "401" in operation["responses"], route
                assert "403" not in operation["responses"], route
                assert "x-permission" not in operation, route
            else:
                assert "bearerAuth" not in str(operation.get("security", [])), route
                assert "x-permission" not in operation, route


def _scope(path: str) -> Any:
    return {"type": "http", "path": path, "root_path": "", "headers": [], "query_string": b""}


def test_cors_matcher_agrees_with_bearer_map() -> None:
    matcher = BearerRouteMatcher(_app())
    for method, path in list(BEARER) + list(SELF_SCOPED):
        assert not path.startswith(f"{V1}/auth/"), path  # the two CORS scopes are disjoint
        assert matcher(_scope(_fill(path)), method), (method, path)
    for method, path in PUBLIC | COOKIE | APP_CREDENTIAL_ROUTES | DEPLOYER_CREDENTIAL:
        assert not matcher(_scope(_fill(path)), method), (method, path)
    assert not matcher(_scope("/healthz"), "HEAD")
    assert not matcher(_scope(f"{V1}/nope"), "GET")
    assert not matcher(_scope(f"{V1}/apps"), "PUT")  # method not served: 405, not admin


async def test_docs_off_in_production(make_client: MakeClient) -> None:
    app = create_app(Settings(**_PRODUCTION))  # type: ignore[arg-type]
    assert _other_paths(app) == set()
    assert set(_api_routes(app)) == set(_api_routes(_app()))  # every router still mounted
    async with make_client(**_PRODUCTION) as client:
        for path in sorted(DOCS):
            resp = await client.get(path)
            assert resp.status_code == 404, path
            assert resp.json()["error"]["code"] == "not_found", path


# --- runtime sweep -----------------------------------------------------------


def _fill(path: str) -> str:
    return path.replace("{key}", "stoktok").format_map(
        {
            name: uuid.uuid4()
            for name in (
                "org_id",
                "audit_log_id",
                "user_id",
                "assignment_id",
                "permission_id",
                "role_id",
                "credential_id",
                "request_id",
                "entitlement_id",
                "invitation_id",
                "session_id",
                "report_id",
                "attachment_id",
                "release_id",
                "metric_id",
            )
        }
        | {"environment": "production", "version": "v1.2.3"}
    )


async def _call(
    client: AsyncClient, method: str, path: str, headers: dict[str, str] | None = None
) -> Any:
    body = {} if method in {"POST", "PATCH", "PUT"} else None
    return await client.request(method, _fill(path), json=body, headers=headers)


@pytest.mark.parametrize(("method", "path"), list(BEARER) + sorted(SELF_SCOPED))
async def test_every_bearer_route_401_without_token(
    client: AsyncClient, method: str, path: str
) -> None:
    resp = await _call(client, method, path)
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"
    assert resp.headers["www-authenticate"].startswith("Bearer ")


@pytest.mark.parametrize(("method", "path"), list(BEARER) + sorted(SELF_SCOPED))
async def test_every_bearer_route_401_with_cookie_only(
    client: AsyncClient, db_session: AsyncSession, method: str, path: str
) -> None:
    staff = await make_staff(db_session, "admin:*")
    raw, _, _ = await make_device(db_session, staff)
    resp = await _call(client, method, path, auth_headers(cookie=raw))
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"


async def test_public_routes_reachable_without_token(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await make_login_app(db_session)
    for path in ("/healthz", "/readyz", "/.well-known/jwks.json", f"{V1}/apps/stoktok/roles"):
        assert (await client.get(path)).status_code == 200, path
    for path in ("signup", "login", "verify-email", "password/forgot", "password/reset"):
        resp = await client.post(f"{V1}/auth/{path}", json={}, headers=auth_headers())
        assert resp.status_code != 401 or resp.json()["error"]["code"] != "unauthorized", path
        assert "www-authenticate" not in resp.headers, path


async def test_cookie_routes_not_bearer_guarded(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await make_login_app(db_session)
    staff = await make_staff(db_session, "admin:*")
    token = mint(staff)
    for method, path in COOKIE:
        url = path.replace("{key}", "stoktok")
        body = {} if method == "POST" else None
        no_header = await client.request(method, url, json=body)
        assert no_header.json()["error"]["code"] == "app_header_required", path
        for headers in (auth_headers(), {**auth_headers(), **bearer(token)}):
            resp = await client.request(method, url, json=body, headers=headers)
            assert resp.status_code == 401, path
            assert resp.json()["error"]["code"] == "session_invalid", path
            assert "www-authenticate" not in resp.headers, path


# --- app credential route (USR-05b) -----------------------------------------


@pytest.mark.parametrize(("method", "path"), sorted(APP_CREDENTIAL_ROUTES))
async def test_app_credential_route_no_cors(
    client: AsyncClient, db_session: AsyncSession, method: str, path: str
) -> None:
    await AppService(db_session).set_admin_origins(
        AdminOriginsSet(origins=["https://admin-portal.mmlabs.online"]), app_env="test"
    )
    await make_app(db_session, "stoktok", origins=["https://stoktok.mmlabs.online"])
    url = _fill(path)
    for origin in ("https://admin-portal.mmlabs.online", "https://stoktok.mmlabs.online"):
        resp = await client.request(method, url, json={}, headers={"Origin": origin})
        assert resp.status_code == 401
        assert "access-control-allow-origin" not in resp.headers
        pre = await client.options(
            url,
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": "authorization",
            },
        )
        assert "access-control-allow-origin" not in pre.headers


async def test_app_credential_route_401_without_credential(client: AsyncClient) -> None:
    for method, path in APP_CREDENTIAL_ROUTES:
        resp = await _call(client, method, path)
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "unauthorized"
        assert resp.headers["www-authenticate"].startswith('Bearer realm="app"')


@pytest.mark.parametrize(("method", "path"), sorted(APP_CREDENTIAL_ROUTES))
async def test_admin_jwt_on_app_credential_route_401(
    client: AsyncClient, db_session: AsyncSession, method: str, path: str
) -> None:
    staff = await make_staff(db_session, "admin:*")
    resp = await _call(client, method, path, bearer(mint(staff)))
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"].startswith('Bearer realm="app"')


@pytest.mark.parametrize(("method", "path"), list(BEARER) + sorted(SELF_SCOPED))
async def test_credential_on_bearer_routes_401(
    client: AsyncClient, db_session: AsyncSession, method: str, path: str
) -> None:
    app = await make_app(db_session, "stoktok")
    _, raw = await make_credential(db_session, app)
    resp = await _call(client, method, path, bearer(raw))
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"
    assert resp.headers["www-authenticate"].startswith('Bearer realm="admin"')


# --- deployer credential (ADM-035): refused by every other auth class -----------


def _deployer_raw() -> str:
    return new_deployer_key()[1]


@pytest.mark.parametrize(("method", "path"), sorted(DEPLOYER_CREDENTIAL))
async def test_deployer_route_no_cors(
    client: AsyncClient, db_session: AsyncSession, method: str, path: str
) -> None:
    await AppService(db_session).set_admin_origins(
        AdminOriginsSet(origins=["https://admin-portal.mmlabs.online"]), app_env="test"
    )
    await make_app(db_session, "stoktok", origins=["https://stoktok.mmlabs.online"])
    url = _fill(path)
    for origin in ("https://admin-portal.mmlabs.online", "https://stoktok.mmlabs.online"):
        resp = await client.request(method, url, json={}, headers={"Origin": origin})
        assert resp.status_code == 401
        assert "access-control-allow-origin" not in resp.headers
        pre = await client.options(
            url,
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": "authorization",
            },
        )
        assert "access-control-allow-origin" not in pre.headers


@pytest.mark.parametrize(("method", "path"), sorted(DEPLOYER_CREDENTIAL))
async def test_admin_jwt_on_deployer_route_401(
    client: AsyncClient, db_session: AsyncSession, method: str, path: str
) -> None:
    staff = await make_staff(db_session, "admin:*")
    resp = await _call(client, method, path, bearer(mint(staff)))
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == 'Bearer realm="deployer"'


@pytest.mark.parametrize(("method", "path"), sorted(DEPLOYER_CREDENTIAL))
async def test_app_credential_on_deployer_route_401(
    client: AsyncClient, db_session: AsyncSession, method: str, path: str
) -> None:
    app = await make_app(db_session, "stoktok")
    _, raw = await make_credential(db_session, app, scope="releases")
    resp = await _call(client, method, path, bearer(raw))
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == 'Bearer realm="deployer"'


@pytest.mark.parametrize(("method", "path"), list(BEARER) + sorted(SELF_SCOPED))
async def test_deployer_key_on_bearer_routes_401(
    client: AsyncClient, method: str, path: str
) -> None:
    resp = await _call(client, method, path, bearer(_deployer_raw()))
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"
    assert resp.headers["www-authenticate"].startswith('Bearer realm="admin"')


@pytest.mark.parametrize(("method", "path"), sorted(APP_CREDENTIAL_ROUTES))
async def test_deployer_key_on_app_credential_route_401(
    client: AsyncClient, method: str, path: str
) -> None:
    resp = await _call(client, method, path, bearer(_deployer_raw()))
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"


async def test_deployer_key_on_cookie_routes_unauthenticated(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await make_login_app(db_session)
    for method, path in COOKIE:
        url = path.replace("{key}", "stoktok")
        body = {} if method == "POST" else None
        headers = {**auth_headers(), **bearer(_deployer_raw())}
        resp = await client.request(method, url, json=body, headers=headers)
        assert resp.status_code == 401, path
        assert resp.json()["error"]["code"] == "session_invalid", path
        assert "www-authenticate" not in resp.headers, path
