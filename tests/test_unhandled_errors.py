"""ADM-048: the catch-all 500 in the R6 envelope, without leaking internals."""

import asyncio
import logging
import uuid
from secrets import token_hex
from typing import Any

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.types import Message, Receive, Scope, Send

from app.api.deps import SessionDep
from app.core.cors import ADMIN_POLICY
from app.core.errors import (
    INTERNAL_ERROR_MESSAGE,
    NotFoundError,
    UnhandledErrorMiddleware,
    _db_fields,
    _log_unhandled,
)
from app.modules.admin_auth.deps import current_admin
from app.modules.organizations.models import Organization
from app.modules.rbac.schemas import AdminOriginsSet
from app.modules.rbac.service import AppService
from tests.auth_factories import ORIGIN, make_login_app
from tests.conftest import MakeStrictApp

LOGGER = "app.core.errors"
ADMIN_ORIGIN = "https://admin-portal.mmlabs.online"
BOOM = "/api/v1/__test/boom"
EXPECTED = {"error": {"code": "internal_error", "message": INTERNAL_ERROR_MESSAGE, "details": None}}


@pytest.fixture
def log(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> pytest.LogCaptureFixture:
    # The migrations' `fileConfig` (session fixture) disables loggers that already exist.
    monkeypatch.setattr(logging.getLogger(LOGGER), "disabled", False)
    caplog.set_level(logging.ERROR, logger=LOGGER)
    return caplog


def _records(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if r.name == LOGGER and r.getMessage().startswith("unhandled_exception")
    ]


async def _boom(mode: str, body: dict[str, Any], q: str = "") -> None:
    if mode == "404":
        raise NotFoundError("Nope")
    if mode == "db":
        raise RuntimeError("unused")
    raise RuntimeError(f"SELECT * FROM users WHERE email = '{body.get('value')}'")  # noqa: S608


def _app(make_strict_app: MakeStrictApp, **kwargs: Any) -> FastAPI:
    app = make_strict_app(**kwargs)

    async def boom(mode: str, body: dict[str, Any], session: SessionDep, q: str = "") -> None:
        if mode == "db":
            await session.execute(text("SELECT CAST(:v AS text)::integer"), {"v": body["value"]})
        if mode == "org":
            session.add(Organization(name="x", slug=body["value"]))
            await session.flush()
        await _boom(mode, body, q)

    async def auth_boom(mode: str) -> None:
        await _boom(mode, {})

    async def admin_boom(mode: str) -> None:
        await _boom(mode, {})

    app.add_api_route(f"{BOOM}/{{mode}}", boom, methods=["POST"])
    app.add_api_route("/api/v1/auth/__test/boom/{mode}", auth_boom, methods=["GET"])
    app.add_api_route(
        "/api/v1/__test/admin-boom/{mode}",
        admin_boom,
        methods=["GET"],
        dependencies=[Depends(current_admin)],
    )
    return app


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_500_envelope_exact(make_strict_app: MakeStrictApp) -> None:
    async with _client(_app(make_strict_app)) as c:
        resp = await c.post(f"{BOOM}/x", json={"value": "v"})
    assert resp.status_code == 500
    assert resp.json() == EXPECTED
    assert resp.headers["content-type"] == "application/json"
    assert resp.headers["x-request-id"]


async def test_500_no_leak_in_body_or_log(
    make_strict_app: MakeStrictApp, log: pytest.LogCaptureFixture
) -> None:
    secret = f"leak-{uuid.uuid4().hex}@example.com tok_{token_hex(8)}"
    secret2 = f"qs-{token_hex(8)}"
    async with _client(_app(make_strict_app)) as c:
        resp = await c.post(f"{BOOM}/concrete", json={"value": secret}, params={"q": secret2})
    assert resp.status_code == 500
    for banned in (secret, "Traceback", "SELECT", "RuntimeError"):
        assert banned not in resp.text
    records = _records(log)
    assert len(records) == 1
    line = records[0]
    assert f"request_id={resp.headers['x-request-id']}" in line
    assert "exc_type=RuntimeError" in line
    assert "route=/api/v1/__test/boom/{mode}" in line
    assert "test_unhandled_errors.py:" in line and " in _boom" in line
    for banned in (secret, secret2, "concrete", "q=", "?"):
        assert banned not in log.text


async def test_500_db_error_log_without_parameters(
    make_strict_app: MakeStrictApp, log: pytest.LogCaptureFixture
) -> None:
    secret = f"leak-{token_hex(8)}"
    async with _client(_app(make_strict_app)) as c:
        resp = await c.post(f"{BOOM}/db", json={"value": secret})
    assert resp.status_code == 500
    assert resp.json() == EXPECTED
    records = _records(log)
    assert len(records) == 1
    assert "sqlstate=22P02" in records[0]
    assert "exc_type=DBAPIError" in records[0] or "DBAPIError" in records[0]
    for banned in (secret, "[SQL:", "[parameters:", "invalid input syntax"):
        assert banned not in log.text


async def _cors_parity(c: AsyncClient, url: str, origin: str, credentials: bool) -> None:
    r500 = await c.get(url.format(mode="500"), headers={"Origin": origin})
    r404 = await c.get(url.format(mode="404"), headers={"Origin": origin})
    assert r500.status_code == 500
    assert r404.status_code == 404
    names = ["access-control-allow-origin", "access-control-expose-headers", "vary"]
    for name in names:
        assert r500.headers[name] == r404.headers[name], name
    assert r500.headers["access-control-allow-origin"] == origin
    assert (
        r500.headers["cache-control"] == r404.headers["cache-control"] == "no-store, no-transform"
    )
    assert r500.headers.get("access-control-allow-credentials") == ("true" if credentials else None)
    assert r500.headers["x-request-id"] and r404.headers["x-request-id"]


async def test_500_cors_parity_identity(
    make_strict_app: MakeStrictApp, db_session: AsyncSession
) -> None:
    await make_login_app(db_session)
    await db_session.commit()
    async with _client(_app(make_strict_app)) as c:
        await _cors_parity(c, "/api/v1/auth/__test/boom/{mode}", ORIGIN, True)


async def test_500_cors_parity_admin(
    make_strict_app: MakeStrictApp, db_session: AsyncSession
) -> None:
    await AppService(db_session).set_admin_origins(
        AdminOriginsSet(origins=[ADMIN_ORIGIN]), app_env="test"
    )
    await db_session.commit()
    async with _client(_app(make_strict_app, admin_permissions=["admin:*"])) as c:
        await _cors_parity(c, "/api/v1/__test/admin-boom/{mode}", ADMIN_ORIGIN, False)
        resp = await c.get("/api/v1/__test/admin-boom/500", headers={"Origin": ADMIN_ORIGIN})
        assert resp.headers["access-control-expose-headers"] == ADMIN_POLICY.expose_headers


async def test_500_rolls_back(make_strict_app: MakeStrictApp, db_session: AsyncSession) -> None:
    await db_session.commit()
    slug = f"adm048-{uuid.uuid4().hex[:8]}"
    async with _client(_app(make_strict_app)) as c:
        resp = await c.post(f"{BOOM}/org", json={"value": slug})
    assert resp.status_code == 500
    found = await db_session.scalar(select(Organization).where(Organization.slug == slug))
    assert found is None


async def test_404_and_422_unchanged_with_middleware(make_strict_app: MakeStrictApp) -> None:
    async with _client(_app(make_strict_app)) as c:
        r404 = await c.get("/api/v1/__nope__")
        r422 = await c.post(f"{BOOM}/x", json=["not", "an", "object"])
    assert r404.status_code == 404
    assert r404.json()["error"]["code"] == "not_found"
    assert r404.json()["error"]["message"] == "Not Found"
    assert r422.status_code == 422
    assert r422.json()["error"]["code"] == "validation_error"


def _scope(kind: str = "http") -> Scope:
    return {"type": kind, "method": "GET", "path": "/x", "state": {"request_id": "rid"}}


async def _noop_receive() -> Message:
    return {"type": "http.disconnect"}


async def test_cancelled_error_propagates(log: pytest.LogCaptureFixture) -> None:
    sent: list[Message] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        raise asyncio.CancelledError

    async def send(message: Message) -> None:
        sent.append(message)

    with pytest.raises(asyncio.CancelledError):
        await UnhandledErrorMiddleware(inner)(_scope(), _noop_receive, send)
    assert sent == []
    assert _records(log) == []


async def test_started_response_reraises(log: pytest.LogCaptureFixture) -> None:
    sent: list[Message] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise RuntimeError("late")

    async def send(message: Message) -> None:
        sent.append(message)

    with pytest.raises(RuntimeError):
        await UnhandledErrorMiddleware(inner)(_scope(), _noop_receive, send)
    starts = [m for m in sent if m["type"] == "http.response.start"]
    assert [m["status"] for m in starts] == [200]
    assert len(_records(log)) == 1


async def test_non_http_scope_passes_through() -> None:
    seen: list[str] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(scope["type"])
        raise RuntimeError("lifespan")

    async def send(message: Message) -> None:
        raise AssertionError

    with pytest.raises(RuntimeError):
        await UnhandledErrorMiddleware(inner)(_scope("lifespan"), _noop_receive, send)
    assert seen == ["lifespan"]


class _Cause(Exception):
    constraint_name = "uq_users_email"


class _Orig(Exception):
    sqlstate = "23505"


def _integrity(sqlstate: str = "23505", constraint: str = "uq_users_email") -> IntegrityError:
    cause = _Cause("dup x@example.com")
    cause.constraint_name = constraint  # type: ignore[assignment]
    orig = _Orig("dup x@example.com")
    orig.sqlstate = sqlstate  # type: ignore[assignment]
    orig.__cause__ = cause
    return IntegrityError("INSERT INTO users (email) VALUES ($1)", ("x@example.com",), orig)


def test_db_fields_from_integrity_error(log: pytest.LogCaptureFixture) -> None:
    exc = _integrity()
    assert _db_fields(exc) == ("23505", "uq_users_email")
    _log_unhandled(_scope(), exc)
    assert "sqlstate=23505" in log.text and "constraint=uq_users_email" in log.text
    assert "x@example.com" not in log.text and "INSERT" not in log.text
    assert _db_fields(_integrity("x y", "a b;")) == (None, None)
