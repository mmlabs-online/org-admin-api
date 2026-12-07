"""USR-45 (ADR-0031): `POST /api/v1/app-credentials/introspect`, R3 class 4 (a)."""

import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.app_credentials.models import AppCredential
from app.modules.audit.models import AuditLog
from app.modules.rbac.models import App
from tests.admin_auth_factories import bearer, make_staff, mint
from tests.app_credential_factories import make_credential
from tests.conftest import MakeClient
from tests.rbac_factories import make_app

URL = "/api/v1/app-credentials/introspect"
INACTIVE = b'{"active":false}'
FAKE = "mmak_" + "0" * 16 + "_" + "x" * 43


def _auth(raw: str) -> dict[str, str]:
    return bearer(raw)


class Setup:
    service: App
    caller: str
    caller_key_id: str


async def _setup(db: AsyncSession) -> Setup:
    s = Setup()
    s.service = await make_app(db, "mail-service")
    cred, s.caller = await make_credential(db, s.service, scope="credentials:introspect")
    s.caller_key_id = cred.key_id
    await db.commit()
    return s


async def _target(
    db: AsyncSession, scope: str = "mail:send", *, key: str | None = None, **kwargs: bool
) -> tuple[AppCredential, str]:
    app = await make_app(db, key or f"app-{uuid.uuid4().hex[:8]}")
    out = await make_credential(db, app, scope=scope, **kwargs)
    await db.commit()
    return out


async def _post(client: AsyncClient, caller: str, token: str) -> tuple[int, bytes]:
    resp = await client.post(URL, json={"token": token}, headers=_auth(caller))
    return resp.status_code, resp.content


@pytest.fixture
async def setup(db_session: AsyncSession) -> AsyncIterator[Setup]:
    yield await _setup(db_session)


async def test_active_mail_send_key(
    client: AsyncClient, db_session: AsyncSession, setup: Setup
) -> None:
    _, raw = await _target(db_session, key="simap")
    resp = await client.post(URL, json={"token": raw}, headers=_auth(setup.caller))
    assert resp.status_code == 200
    assert resp.content == b'{"active":true,"app_key":"simap","scope":"mail:send"}'


async def test_admin_app_mail_send_key_active(
    client: AsyncClient, db_session: AsyncSession, setup: Setup
) -> None:
    admin = await db_session.scalar(select(App).where(App.key == "admin"))
    assert admin is not None
    _, raw = await make_credential(db_session, admin, scope="mail:send")
    await db_session.commit()
    resp = await client.post(URL, json={"token": raw}, headers=_auth(setup.caller))
    assert resp.json() == {"active": True, "app_key": "admin", "scope": "mail:send"}


@pytest.mark.parametrize(
    "case",
    [
        "unknown",
        "malformed",
        "wrong_secret",
        "revoked",
        "manifest_scope",
        "usage_write_scope",
        "disabled_app",
        "deployer_key",
    ],
)
async def test_inactive_tokens_identical_body(
    client: AsyncClient, db_session: AsyncSession, setup: Setup, case: str
) -> None:
    from app.modules.deployer_credentials.codec import new_credential as new_deployer_key

    token = FAKE
    if case == "malformed":
        token = "not-a-key"
    elif case == "wrong_secret":
        cred, raw = await _target(db_session)
        token = raw[:-4] + "AAAA"
        assert token != raw and cred.key_id in token
    elif case == "revoked":
        token = (await _target(db_session, revoked=True))[1]
    elif case == "manifest_scope":
        token = (await _target(db_session, "manifest"))[1]
    elif case == "usage_write_scope":
        token = (await _target(db_session, "usage:write"))[1]
    elif case == "disabled_app":
        cred, token = await _target(db_session)
        await db_session.execute(update(App).where(App.id == cred.app_id).values(status="disabled"))
        await db_session.commit()
    elif case == "deployer_key":
        token = new_deployer_key()[1]
    status, content = await _post(client, setup.caller, token)
    assert status == 200
    assert content == INACTIVE


async def test_introspect_key_itself_inactive(client: AsyncClient, setup: Setup) -> None:
    assert await _post(client, setup.caller, setup.caller) == (200, INACTIVE)


async def test_disable_app_flips_to_inactive(
    client: AsyncClient, db_session: AsyncSession, setup: Setup
) -> None:
    cred, raw = await _target(db_session)
    assert (await _post(client, setup.caller, raw))[1] != INACTIVE
    await db_session.execute(update(App).where(App.id == cred.app_id).values(status="disabled"))
    await db_session.commit()
    assert await _post(client, setup.caller, raw) == (200, INACTIVE)


async def _last_used(db: AsyncSession, row_id: uuid.UUID) -> datetime | None:
    return await db.scalar(
        select(AppCredential.last_used_at)
        .where(AppCredential.id == row_id)
        .execution_options(populate_existing=True)
    )


async def test_active_touches_target_last_used_throttled(
    client: AsyncClient, db_session: AsyncSession, setup: Setup
) -> None:
    cred, raw = await _target(db_session)
    revoked, revoked_raw = await _target(db_session, revoked=True)
    row_id = cred.id
    assert await _last_used(db_session, row_id) is None
    await _post(client, setup.caller, raw)
    first = await _last_used(db_session, row_id)
    assert first is not None
    await _post(client, setup.caller, raw)  # within 60 s: unchanged
    assert await _last_used(db_session, row_id) == first
    await _post(client, setup.caller, revoked_raw)  # inactive never writes
    assert await _last_used(db_session, revoked.id) is None
    old = datetime.now(UTC) - timedelta(minutes=5)
    await db_session.execute(
        update(AppCredential).where(AppCredential.id == row_id).values(last_used_at=old)
    )
    await db_session.commit()
    await _post(client, setup.caller, raw)
    touched = await _last_used(db_session, row_id)
    assert touched is not None and touched > old


async def test_no_auth_401(client: AsyncClient) -> None:
    resp = await client.post(URL, json={"token": FAKE})
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == 'Bearer realm="app"'


async def test_admin_jwt_401(client: AsyncClient, db_session: AsyncSession) -> None:
    staff = await make_staff(db_session, "admin:*")
    resp = await client.post(URL, json={"token": FAKE}, headers=bearer(mint(staff)))
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == 'Bearer realm="app"'


async def test_deployer_key_401(client: AsyncClient) -> None:
    from app.modules.deployer_credentials.codec import new_credential as new_deployer_key

    resp = await client.post(URL, json={"token": FAKE}, headers=bearer(new_deployer_key()[1]))
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == 'Bearer realm="app"'


async def _denied_rows(db: AsyncSession) -> list[AuditLog]:
    rows = await db.scalars(
        select(AuditLog)
        .where(AuditLog.action == "app_credential.introspected")
        .execution_options(populate_existing=True)
    )
    return list(rows)


async def test_other_app_key_403_mismatch(
    client: AsyncClient, db_session: AsyncSession, setup: Setup
) -> None:
    _, other = await _target(db_session, key="simap")
    resp = await client.post(URL, json={"token": FAKE}, headers=_auth(other))
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "app_credential_mismatch"
    rows = await _denied_rows(db_session)
    assert [(r.outcome, r.changes) for r in rows] == [
        ("denied", {"reason": "app_credential_mismatch"})
    ]


async def test_mail_service_wrong_scope_403(
    client: AsyncClient, db_session: AsyncSession, setup: Setup
) -> None:
    _, raw = await make_credential(db_session, setup.service, scope="releases")
    await db_session.commit()
    resp = await client.post(URL, json={"token": FAKE}, headers=_auth(raw))
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "app_credential_scope"
    rows = await _denied_rows(db_session)
    assert [(r.outcome, r.changes) for r in rows] == [
        ("denied", {"reason": "app_credential_scope"})
    ]


async def test_disabled_mail_service_403(
    client: AsyncClient, db_session: AsyncSession, setup: Setup
) -> None:
    await db_session.execute(
        update(App).where(App.id == setup.service.id).values(status="disabled")
    )
    await db_session.commit()
    resp = await client.post(URL, json={"token": FAKE}, headers=_auth(setup.caller))
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "app_disabled"


async def test_query_key_param_ignored(
    client: AsyncClient, db_session: AsyncSession, setup: Setup
) -> None:
    _, other = await _target(db_session, key="simap")
    resp = await client.post(f"{URL}?key=simap", json={"token": FAKE}, headers=_auth(other))
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "app_credential_mismatch"


async def test_missing_token_422(client: AsyncClient, setup: Setup) -> None:
    for body in ({}, {"token": 5}, {"token": None}):
        resp = await client.post(URL, json=body, headers=_auth(setup.caller))
        assert resp.status_code == 422


async def test_extra_field_422(client: AsyncClient, setup: Setup) -> None:
    resp = await client.post(URL, json={"token": FAKE, "x": 1}, headers=_auth(setup.caller))
    assert resp.status_code == 422


async def _chunks() -> AsyncIterator[bytes]:
    yield b"{}"


async def test_body_too_large_413_and_length_411(client: AsyncClient, setup: Setup) -> None:
    headers = {**_auth(setup.caller), "Content-Type": "application/json"}
    big = await client.post(URL, content=b'{"token":"' + b"a" * 2048 + b'"}', headers=headers)
    assert big.status_code == 413
    no_length = await client.post(URL, content=_chunks(), headers=headers)
    assert no_length.status_code == 411


async def test_wrong_content_type_415(client: AsyncClient, setup: Setup) -> None:
    resp = await client.post(
        URL, content=b"{}", headers={**_auth(setup.caller), "Content-Type": "text/plain"}
    )
    assert resp.status_code == 415


async def test_per_ip_429(make_client: MakeClient, setup: Setup) -> None:
    async with make_client(credential_introspect_rate_limit=1) as c:
        assert (await _post(c, setup.caller, FAKE))[0] == 200
        assert (await _post(c, setup.caller, FAKE))[0] == 429
        resp = await c.post(URL, json={"token": FAKE})  # before auth
        assert resp.status_code == 429


async def test_per_key_429(make_client: MakeClient, setup: Setup) -> None:
    async with make_client(credential_introspect_key_rate_limit=2) as c:
        assert (await _post(c, setup.caller, FAKE))[0] == 200
        assert (await _post(c, setup.caller, FAKE))[0] == 200
        resp = await c.post(URL, json={"token": FAKE}, headers=_auth(setup.caller))
        assert resp.status_code == 429
        assert resp.headers["Retry-After"]


async def test_failed_auth_ip_429(make_client: MakeClient, setup: Setup) -> None:
    bad = _auth(FAKE)
    async with make_client(credential_introspect_auth_failed_rate_limit=2) as c:
        for _ in range(2):
            assert (await c.post(URL, json={"token": FAKE}, headers=bad)).status_code == 401
        assert (await c.post(URL, json={"token": FAKE}, headers=bad)).status_code == 429
        assert (await _post(c, setup.caller, FAKE))[0] == 200  # success does not count


async def test_inactive_results_never_count_as_auth_failures(
    make_client: MakeClient, db_session: AsyncSession, setup: Setup
) -> None:
    _, raw = await _target(db_session)
    async with make_client(credential_introspect_auth_failed_rate_limit=1) as c:
        for _ in range(5):
            assert await _post(c, setup.caller, FAKE) == (200, INACTIVE)
        assert (await _post(c, setup.caller, raw))[0] == 200


async def test_cache_control_no_store(
    client: AsyncClient, db_session: AsyncSession, setup: Setup
) -> None:
    _, raw = await _target(db_session)
    for token in (raw, FAKE):
        resp = await client.post(URL, json={"token": token}, headers=_auth(setup.caller))
        assert "no-store" in resp.headers["Cache-Control"]


async def test_token_never_logged_audited_or_echoed(
    client: AsyncClient,
    db_session: AsyncSession,
    setup: Setup,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "SECRETVALUEFORTEST" + "y" * 25
    token = "mmak_" + "1" * 16 + "_" + secret
    _, other = await _target(db_session, key="simap")
    # `migrations/env.py` runs `fileConfig`, which disables existing loggers for the test session:
    # turn the loggers this route writes to back on, or the assertion below proves nothing.
    loggers = [
        logging.getLogger(n) for n in ("app.modules.app_credentials.service", "uvicorn.access")
    ]
    was_disabled = [lg.disabled for lg in loggers]
    for lg in loggers:
        lg.disabled = False
    try:
        with caplog.at_level(logging.DEBUG):
            await client.post(URL, json={"token": token}, headers=_auth(setup.caller))
            await client.post(URL, json={"token": token}, headers=_auth(other))  # denied, audited
            bad = await client.post(URL, json={"token": token, "x": 1}, headers=_auth(setup.caller))
    finally:
        for lg, disabled in zip(loggers, was_disabled, strict=True):
            lg.disabled = disabled
    assert "app_credential_introspected" in caplog.text  # the service logger was captured
    assert secret not in caplog.text
    assert secret not in bad.text
    audit = await db_session.scalars(select(AuditLog).execution_options(populate_existing=True))
    for row in audit:
        assert secret not in repr(row.changes) and secret not in repr(row.__dict__)


async def test_no_audit_row_on_success(
    client: AsyncClient, db_session: AsyncSession, setup: Setup
) -> None:
    _, raw = await _target(db_session)
    await _post(client, setup.caller, raw)
    await _post(client, setup.caller, FAKE)
    assert await _denied_rows(db_session) == []
