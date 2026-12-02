"""ADM-063: `Cache-Control: no-transform` everywhere, and a blank `If-Match` is a 412."""

import re
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.types import Message, Receive, Scope, Send

from app.core.cache_control import CacheControlMiddleware, ensure_no_transform
from app.modules.bug_reports.models import BugReport
from tests.conftest import MakeClient, MakeStrictApp
from tests.rbac_factories import make_app, make_org, make_user
from tests.test_admin_cors import ADMIN_ORIGIN, _preflight, _set_admin_origins
from tests.test_entitlements_api import _app as _ent_app
from tests.test_entitlements_api import _grant
from tests.test_rbac_roles_api import BASE as RBAC_BASE
from tests.test_rbac_roles_api import _put_url, _setup
from tests.test_usage_metrics_api import _app as _metric_app
from tests.test_usage_metrics_api import _create as _create_metric

SUPER = ["admin:*"]
NT = "no-store, no-transform"
STRONG = re.compile(r'"[0-9]+"')


# --- pure function and middleware ---------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([], NT),
        ([""], NT),
        (["no-store"], NT),
        (["no-cache"], "no-cache, no-transform"),
        (["public, max-age=300"], "public, max-age=300, no-transform"),
        (["no-store, no-transform"], None),
        (["No-Transform"], None),
        (["private", "max-age=5"], "private, max-age=5, no-transform"),
    ],
)
def test_ensure_no_transform_matrix(values: list[str], expected: str | None) -> None:
    assert ensure_no_transform(values) == expected


async def _run(app: Any, scope: Scope) -> list[Message]:
    sent: list[Message] = []

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Message) -> None:
        sent.append(message)

    await CacheControlMiddleware(app)(scope, receive, send)
    return sent


async def test_middleware_single_header_line() -> None:
    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        headers = [(b"cache-control", b"private"), (b"cache-control", b"max-age=5")]
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        await send({"type": "http.response.body", "body": b"x"})

    sent = await _run(inner, {"type": "http", "headers": []})
    lines = [v for k, v in sent[0]["headers"] if k == b"cache-control"]
    assert lines == [b"private, max-age=5, no-transform"]


async def test_middleware_streaming_untouched() -> None:
    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"a", "more_body": True})
        await send({"type": "http.response.body", "body": b"b", "more_body": False})

    sent = await _run(inner, {"type": "http", "headers": []})
    assert [m["type"] for m in sent] == ["http.response.start"] + ["http.response.body"] * 2
    assert [m["body"] for m in sent[1:]] == [b"a", b"b"]
    assert sent[1]["more_body"] is True
    assert (b"cache-control", NT.encode()) in sent[0]["headers"]


@pytest.mark.parametrize("kind", ["lifespan", "websocket"])
async def test_middleware_non_http_passthrough(kind: str) -> None:
    seen: list[str] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(scope["type"])
        await send({"type": "x"})

    sent = await _run(inner, {"type": kind})
    assert seen == [kind] and sent == [{"type": "x"}]


# --- the five ETag resources -----------------------------------------------------------------

Resource = tuple[str, str, dict[str, Any]]  # (GET url, PATCH/PUT url, body)
Builder = Callable[[AsyncClient, AsyncSession], Awaitable[tuple[str, str, str, dict[str, Any]]]]


async def _bug_report(c: AsyncClient, db: AsyncSession) -> tuple[str, str, str, dict[str, Any]]:
    app = await make_app(db, f"app-{uuid.uuid4().hex[:8]}")
    user = await make_user(db)
    report = BugReport(app_id=app.id, user_id=user.id, description="it broke")
    db.add(report)
    await db.flush()
    url = f"/api/v1/bug-reports/{report.id}"
    return url, "PATCH", url, {"resolution_note": "n"}


async def _organization(c: AsyncClient, db: AsyncSession) -> tuple[str, str, str, dict[str, Any]]:
    org = (await c.post("/api/v1/organizations", json={"slug": "acme", "name": "Acme"})).json()
    url = f"/api/v1/organizations/{org['id']}"
    return url, "PATCH", url, {"name": "Acme 2"}


async def _entitlement(c: AsyncClient, db: AsyncSession) -> tuple[str, str, str, dict[str, Any]]:
    org, app = await make_org(db), await _ent_app(db)
    ent = await _grant(c, org.id, app.key)
    url = f"/api/v1/organizations/{org.id}/entitlements/{ent['id']}"
    return url, "PATCH", url, {"plan": "max"}


async def _role_permissions(
    c: AsyncClient, db: AsyncSession
) -> tuple[str, str, str, dict[str, Any]]:
    _, role = await _setup(db)
    get = f"{RBAC_BASE}/stoktok/role-definitions/{role.id}"
    return get, "PUT", _put_url(role.id), {"permission_keys": ["stoktok:a:read"]}


async def _usage_metric(c: AsyncClient, db: AsyncSession) -> tuple[str, str, str, dict[str, Any]]:
    app = await _metric_app(db)
    metric = await _create_metric(c, app.key)
    url = f"/api/v1/apps/{app.key}/usage-metrics/{metric['id']}"
    return url, "PATCH", url, {"default_limit": 2, "reason": "x"}


BUILDERS = [_bug_report, _organization, _entitlement, _role_permissions, _usage_metric]
IDS = ["bug_report", "organization", "entitlement", "role_permissions", "usage_metric"]


@pytest.mark.parametrize("build", BUILDERS, ids=IDS)
async def test_etag_resources_no_store_no_transform(
    build: Builder, make_client: MakeClient, db_session: AsyncSession
) -> None:
    async with make_client(admin_permissions=SUPER, admin_user=await make_user(db_session)) as c:
        get_url, method, write_url, body = await build(c, db_session)
        got = await c.get(get_url)
        written = await c.request(method, write_url, json=body)
    for resp in (got, written):
        assert resp.status_code == 200, resp.text
        assert resp.headers["cache-control"] == NT
        assert STRONG.fullmatch(resp.headers["etag"])


@pytest.mark.parametrize("blank", ["", " , ", " "])
@pytest.mark.parametrize("build", BUILDERS, ids=IDS)
async def test_blank_if_match_412(
    build: Builder, blank: str, make_client: MakeClient, db_session: AsyncSession
) -> None:
    async with make_client(admin_permissions=SUPER, admin_user=await make_user(db_session)) as c:
        get_url, method, write_url, body = await build(c, db_session)
        before = await c.get(get_url)
        resp = await c.request(method, write_url, json=body, headers={"If-Match": blank})
        after = await c.get(get_url)
    assert resp.status_code == 412, resp.text
    assert resp.json()["error"]["code"] == "precondition_failed"
    assert resp.headers["etag"] == before.headers["etag"]
    assert resp.headers["cache-control"] == NT
    assert after.json() == before.json()


async def test_if_match_absent_star_weak_unchanged(admin_client: AsyncClient) -> None:
    org = (await admin_client.post("/api/v1/organizations", json={"slug": "a", "name": "A"})).json()
    url = f"/api/v1/organizations/{org['id']}"
    assert (await admin_client.patch(url, json={"name": "B"})).status_code == 200
    assert (
        await admin_client.patch(url, json={"name": "C"}, headers={"If-Match": "*"})
    ).status_code == 200
    current = (await admin_client.get(url)).headers["etag"]
    weak = await admin_client.patch(url, json={"name": "D"}, headers={"If-Match": f"W/{current}"})
    assert weak.status_code == 412


# --- responses without an ETag -----------------------------------------------------------------


async def test_list_404_422_no_transform(admin_client: AsyncClient) -> None:
    responses: list[Response] = [
        await admin_client.get("/api/v1/organizations"),
        await admin_client.get(f"/api/v1/organizations/{uuid.uuid4()}"),
        await admin_client.post("/api/v1/organizations", json={}),
        await admin_client.get("/nope"),
    ]
    assert [r.status_code for r in responses] == [200, 404, 422, 404]
    for resp in responses:
        assert resp.headers["cache-control"] == NT


async def test_preflight_no_transform(client: AsyncClient, db_session: AsyncSession) -> None:
    await _set_admin_origins(db_session, ADMIN_ORIGIN)
    admin = await client.options("/api/v1/organizations", headers=_preflight())
    ident = await client.options(
        "/api/v1/auth/login",
        headers={"Origin": "https://nobody.example", "Access-Control-Request-Method": "POST"},
    )
    assert admin.headers["access-control-allow-origin"] == ADMIN_ORIGIN
    for resp in (admin, ident):
        assert resp.headers["cache-control"] == NT


async def test_unhandled_500_no_transform(make_strict_app: MakeStrictApp) -> None:
    app: FastAPI = make_strict_app()

    async def boom() -> None:
        raise RuntimeError("boom")

    app.add_api_route("/__test/boom", boom, methods=["GET"])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        resp = await c.get("/__test/boom")
    assert resp.status_code == 500
    assert resp.headers["cache-control"] == NT


async def test_cacheable_routes_keep_policy(client: AsyncClient, db_session: AsyncSession) -> None:
    await make_app(db_session, "stoktok")
    jwks = await client.get("/.well-known/jwks.json")
    jwks304 = await client.get(
        "/.well-known/jwks.json", headers={"If-None-Match": jwks.headers["etag"]}
    )
    catalog = await client.get("/api/v1/apps/stoktok/roles")
    catalog304 = await client.get(
        "/api/v1/apps/stoktok/roles", headers={"If-None-Match": catalog.headers["etag"]}
    )
    assert (jwks304.status_code, catalog304.status_code) == (304, 304)
    for resp in (jwks, jwks304):
        assert resp.headers["cache-control"] == "public, max-age=300, no-transform"
    for resp in (catalog, catalog304):
        assert resp.headers["cache-control"] == "no-cache, no-transform"
