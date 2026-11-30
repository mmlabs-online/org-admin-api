"""ADM-031: bug report retention purge (service and repository), real Postgres, fake Drive."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.db.session import SessionLocal
from app.modules.attachments import drive as drive_mod
from app.modules.attachments.drive import GoogleDriveStore
from app.modules.attachments.store import DisabledAttachmentStore
from app.modules.audit.models import AuditLog
from app.modules.audit.service import AuditLogger
from app.modules.bug_reports import retention as retention_mod
from app.modules.bug_reports.models import BugReport, BugReportAttachment
from app.modules.bug_reports.retention import (
    BugReportRetentionRepository,
    BugReportRetentionService,
)
from app.modules.rbac.models import App
from app.modules.users.models import User
from tests.auth_factories import make_login_app, make_login_user
from tests.conftest import TEST_DATABASE_URL
from tests.fake_drive import ROOT_ID, FakeDrive, drive_settings
from tests.purge_plan import force_rescanned_semijoin

FILE_ACTION = "bug_report_attachments.purged"
REPORT_ACTION = "bug_reports.purged"
DAY = 86400


@dataclass
class World:
    app: App
    user: User
    fake: FakeDrive
    store: GoogleDriveStore


@pytest.fixture
async def w(db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[World]:
    monkeypatch.setattr(drive_mod, "_BACKOFF_BASE_SECONDS", 0.0)
    fake = FakeDrive()
    store = GoogleDriveStore(drive_settings(), fake.transport)
    app = await make_login_app(db_session, "ricotdin")
    user = await make_login_user(db_session)
    yield World(app, user, fake, store)
    await store.aclose()


async def report(
    db: AsyncSession,
    w: World,
    *,
    created: int = DAY,
    done: int | None = None,
    files: int = 1,
    marked: int = 0,
) -> tuple[uuid.UUID, list[uuid.UUID]]:
    """A report created `created` seconds ago, done `done` seconds ago (None = open), with
    `files` live attachments (plus `marked` already marked deleted)."""
    row = BugReport(app_id=w.app.id, user_id=w.user.id, description="SENTINEL-DESCRIPTION")
    if done is not None:
        row.status = "done"
        row.handled_at = datetime.now(UTC)  # replaced below
    db.add(row)
    await db.flush()
    await db.execute(
        text(
            "UPDATE bug_reports SET"
            " created_at = now() - make_interval(secs => CAST(:c AS double precision)),"
            " handled_at = CASE WHEN CAST(:d AS double precision) IS NULL THEN NULL"
            " ELSE now() - make_interval(secs => CAST(:d AS double precision)) END WHERE id = :id"
        ),
        {"c": created, "d": done, "id": row.id},
    )
    ids: list[uuid.UUID] = []
    for i in range(files + marked):
        att = BugReportAttachment(
            report_id=row.id,
            drive_file_id=w.fake.add_file(
                parent=ROOT_ID, attachment_id=None, created=datetime.now(UTC)
            ),
            content_type="image/png",
            size_bytes=100,
        )
        db.add(att)
        await db.flush()
        if i >= files:
            await db.execute(
                text("UPDATE bug_report_attachments SET file_deleted_at = now() WHERE id = :i"),
                {"i": att.id},
            )
        ids.append(att.id)
    return row.id, ids


async def live(db: AsyncSession, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    rows = await db.scalars(
        select(BugReportAttachment.id).where(
            BugReportAttachment.id.in_(ids), BugReportAttachment.file_deleted_at.is_(None)
        )
    )
    return set(rows.all())


async def rows(db: AsyncSession, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    found = await db.scalars(select(BugReportAttachment.id).where(BugReportAttachment.id.in_(ids)))
    return set(found.all())


async def present(db: AsyncSession, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    found = await db.scalars(select(BugReport.id).where(BugReport.id.in_(ids)))
    return set(found.all())


async def audit(db: AsyncSession, action: str) -> list[AuditLog]:
    found = await db.scalars(select(AuditLog).where(AuditLog.action == action))
    return list(found.all())


async def drive_files(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    found = await db.execute(
        select(BugReportAttachment.id, BugReportAttachment.drive_file_id).where(
            BugReportAttachment.id.in_(ids)
        )
    )
    return {a: f for a, f in found.all()}


async def run(db: AsyncSession, w: World, **kw: int):  # type: ignore[no-untyped-def]
    return await BugReportRetentionService(db, **kw).run(w.store, apply=True)


async def test_done_attachments_boundary(db_session: AsyncSession, w: World) -> None:
    a = await report(db_session, w, done=90 * DAY - 1)
    b = await report(db_session, w, done=90 * DAY)
    c = await report(db_session, w, done=90 * DAY + 1)
    stamp = await db_session.scalar(select(BugReport.updated_at).where(BugReport.id == c[0]))
    result = await run(db_session, w)
    assert (result.files, result.files_failed, result.files_pending) == (1, 0, 0)
    assert await live(db_session, a[1] + b[1]) == set(a[1] + b[1])
    assert await live(db_session, c[1]) == set()
    assert await rows(db_session, c[1]) == set(c[1])  # the row stays
    assert w.fake.count("delete") == 1
    assert (
        await db_session.scalar(select(BugReport.updated_at).where(BugReport.id == c[0]))
    ) == stamp
    entries = await audit(db_session, FILE_ACTION)
    assert len(entries) == 1
    assert entries[0].actor_label == "system:cli"
    assert entries[0].target_id is None
    assert set(entries[0].changes or {}) == {"cutoff_done", "cutoff_created", "deleted"}
    assert (entries[0].changes or {})["deleted"] == 1


async def test_reopened_report_keeps_files_and_redone_restarts_the_clock(
    db_session: AsyncSession, w: World
) -> None:
    rid, ids = await report(db_session, w, created=200 * DAY, done=100 * DAY)
    await db_session.execute(
        text("UPDATE bug_reports SET status='open', handled_at=NULL WHERE id=:i"), {"i": rid}
    )
    await run(db_session, w)
    assert await live(db_session, ids) == set(ids)
    await db_session.execute(
        text("UPDATE bug_reports SET status='done', handled_at=now() WHERE id=:i"), {"i": rid}
    )
    await run(db_session, w)
    assert await live(db_session, ids) == set(ids)
    await db_session.execute(
        text("UPDATE bug_reports SET handled_at=now() - interval '91 days' WHERE id=:i"),
        {"i": rid},
    )
    await run(db_session, w)
    assert await live(db_session, ids) == set()


async def test_report_reopened_after_candidate_selection_is_kept(
    db_session: AsyncSession, w: World
) -> None:
    r1, i1 = await report(db_session, w, done=100 * DAY)
    r2, i2 = await report(db_session, w, done=100 * DAY)
    _first, second = sorted([(i1[0], r1), (i2[0], r2)], key=lambda p: p[0])
    reopened = {"done": False}

    class Reopening(GoogleDriveStore):
        async def delete(self, file_id: str) -> None:
            await super().delete(file_id)
            if not reopened["done"]:
                reopened["done"] = True
                await db_session.execute(
                    text("UPDATE bug_reports SET status='open', handled_at=NULL WHERE id=:i"),
                    {"i": second[1]},
                )

    store = Reopening(drive_settings(), w.fake.transport)
    try:
        result = await BugReportRetentionService(db_session).run(store, apply=True)
    finally:
        await store.aclose()
    assert (result.files, result.files_skipped) == (1, 1)
    assert await live(db_session, [second[0]]) == {second[0]}
    assert w.fake.count("delete") == 1


async def test_report_locked_by_another_session_is_skipped(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Committed data on separate sessions, cleaned up by id."""
    monkeypatch.setattr(drive_mod, "_BACKOFF_BASE_SECONDS", 0.0)
    fake = FakeDrive()
    store = GoogleDriveStore(drive_settings(), fake.transport)
    async with SessionLocal() as s:
        app = await make_login_app(s, f"k{uuid.uuid4().hex[:8]}")
        user = await make_login_user(s)
        world = World(app, user, fake, store)
        rid, ids = await report(s, world, done=100 * DAY)
        await s.commit()
    try:
        async with SessionLocal() as holder:
            await holder.execute(
                select(BugReport.id).where(BugReport.id == rid).with_for_update(key_share=True)
            )
            async with SessionLocal() as s:
                result = await asyncio.wait_for(
                    BugReportRetentionService(s).run(store, apply=True), timeout=15
                )
            await holder.rollback()
        assert result.files_skipped >= 1 and result.files == 0
        assert fake.count("delete") == 0
        async with SessionLocal() as s:
            assert await live(s, ids) == set(ids)
    finally:
        await store.aclose()
        async with SessionLocal() as s:
            await s.execute(delete(BugReport).where(BugReport.id == rid))
            await s.execute(delete(User).where(User.id == user.id))
            await s.execute(delete(App).where(App.id == app.id))
            await s.commit()


async def test_reports_older_than_365_days_deleted_with_attachments(
    db_session: AsyncSession, w: World
) -> None:
    year = 365 * DAY
    kept_edge = await report(db_session, w, created=year)
    kept_new = await report(db_session, w, created=year - 1)
    open_old = await report(db_session, w, created=year + 1, files=2)
    done_old = await report(db_session, w, created=year + 5, done=100 * DAY)
    text_only = await report(db_session, w, created=year + 2, files=0)
    marked_only = await report(db_session, w, created=year + 3, files=0, marked=2)
    result = await run(db_session, w, batch_size=2)
    gone = [open_old, done_old, text_only, marked_only]
    assert await present(db_session, [r[0] for r in gone]) == set()
    assert await present(db_session, [kept_edge[0], kept_new[0]]) == {kept_edge[0], kept_new[0]}
    assert await rows(db_session, [i for r in gone for i in r[1]]) == set()  # cascade
    assert (result.reports, result.reports_kept) == (4, 0)
    assert result.files == 3  # 2 + 1 live files; the marked ones need no Drive call
    assert w.fake.count("delete") == 3
    batches = await audit(db_session, REPORT_ACTION)
    assert len(batches) == 2 and sum((b.changes or {})["deleted"] for b in batches) == 4
    assert (batches[0].changes or {})["retention_days"] == 365


async def test_old_report_with_failing_file_is_kept(db_session: AsyncSession, w: World) -> None:
    rid, ids = await report(db_session, w, created=366 * DAY, files=2)
    w.fake.queue("delete", 400)
    result = await run(db_session, w)
    assert result.files_failed == 1 and result.incomplete
    assert (result.reports, result.reports_kept) == (0, 1)
    assert await present(db_session, [rid]) == {rid}
    assert len(await rows(db_session, ids)) == 2
    again = await run(db_session, w)
    assert (again.files, again.reports, again.reports_kept) == (1, 1, 0)
    assert await present(db_session, [rid]) == set()


async def test_drive_failure_on_one_of_three(db_session: AsyncSession, w: World) -> None:
    r = [await report(db_session, w, done=100 * DAY) for _ in range(3)]
    ids = [x[1][0] for x in r]
    w.fake.queue("delete", 400)
    result = await run(db_session, w)
    assert (result.files, result.files_failed, result.files_pending) == (2, 1, 0)
    assert result.drive_errors == {"rejected": 1}
    assert len(await live(db_session, ids)) == 1
    again = await run(db_session, w)
    assert (again.files, again.files_failed) == (1, 0) and not again.incomplete
    assert await live(db_session, ids) == set()


async def test_drive_404_marks_the_row(db_session: AsyncSession, w: World) -> None:
    _, ids = await report(db_session, w, done=100 * DAY)
    del w.fake.files[(await drive_files(db_session, ids))[ids[0]]]
    result = await run(db_session, w)
    assert result.files == 1 and result.files_failed == 0
    assert await live(db_session, ids) == set()


async def test_phase_stops_on_auth_failed(db_session: AsyncSession, w: World) -> None:
    r = [await report(db_session, w, done=100 * DAY) for _ in range(3)]
    w.fake.queue("token", 401)
    result = await run(db_session, w)
    assert result.files == 0 and result.files_failed == 1 and result.files_pending == 2
    assert result.drive_errors and set(result.drive_errors) <= {"auth_failed", "unavailable"}
    assert len(await live(db_session, [x[1][0] for x in r])) == 3


async def test_phase_stops_after_three_unavailable(db_session: AsyncSession, w: World) -> None:
    r = [await report(db_session, w, done=100 * DAY) for _ in range(5)]
    for _ in range(40):
        w.fake.queue("delete", 503)
    result = await run(db_session, w)
    assert (result.files, result.files_failed, result.files_pending) == (0, 3, 2)
    assert result.drive_errors == {"unavailable": 3}
    assert len(await live(db_session, [x[1][0] for x in r])) == 5


async def test_timeout_counts_as_unavailable(
    db_session: AsyncSession, w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(retention_mod, "DRIVE_TIMEOUT_SECONDS", 0.05)

    class Slow(GoogleDriveStore):
        async def delete(self, file_id: str) -> None:
            await asyncio.sleep(5)

    store = Slow(drive_settings(), w.fake.transport)
    r = [await report(db_session, w, done=100 * DAY) for _ in range(4)]
    try:
        result = await BugReportRetentionService(db_session).run(store, apply=True)
    finally:
        await store.aclose()
    assert result.drive_errors == {"unavailable": 3}
    assert (result.files_failed, result.files_pending) == (3, 1)
    assert len(await live(db_session, [x[1][0] for x in r])) == 4


async def test_drive_not_configured(db_session: AsyncSession, w: World) -> None:
    year = 366 * DAY
    plain = await report(db_session, w, created=year, files=0)
    marked = await report(db_session, w, created=year, files=0, marked=1)
    with_file = await report(db_session, w, created=year, files=1)
    result = await BugReportRetentionService(db_session).run(DisabledAttachmentStore(), apply=True)
    assert await present(db_session, [plain[0], marked[0]]) == set()
    assert await present(db_session, [with_file[0]]) == {with_file[0]}
    assert (result.files, result.files_pending, result.reports, result.reports_kept) == (0, 1, 2, 1)
    assert result.incomplete
    assert len(w.fake.requests) == 0


async def test_audit_failure_after_drive_delete_self_heals(
    db_session: AsyncSession, w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, ids = await report(db_session, w, done=100 * DAY)
    real = AuditLogger.record

    async def boom(self: AuditLogger, *a: object, **k: object) -> None:
        raise RuntimeError("audit down")

    monkeypatch.setattr(AuditLogger, "record", boom)
    with pytest.raises(RuntimeError):
        await run(db_session, w)
    await db_session.rollback()
    monkeypatch.setattr(AuditLogger, "record", real)
    assert await live(db_session, ids) == set(ids)  # the row is still live
    assert w.fake.count("delete") == 1
    result = await run(db_session, w)  # the next delete answers 404: success
    assert result.files == 1 and await live(db_session, ids) == set()
    assert len(await audit(db_session, FILE_ACTION)) == 1


async def test_dry_run_changes_nothing(
    db_session: AsyncSession, w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def no_op(self: BugReportRetentionRepository) -> None:
        return None

    monkeypatch.setattr(BugReportRetentionRepository, "start_read_only", no_op)
    done = await report(db_session, w, done=100 * DAY)
    old = await report(db_session, w, created=400 * DAY, files=2)
    await report(db_session, w, done=DAY)
    result = await BugReportRetentionService(db_session).run(None, apply=False)
    assert (result.files, result.reports) == (3, 1)
    assert len(w.fake.requests) == 0
    assert len(await live(db_session, done[1] + old[1])) == 3
    assert await present(db_session, [old[0]]) == {old[0]}
    assert await audit(db_session, FILE_ACTION) == []
    assert await audit(db_session, REPORT_ACTION) == []


async def test_dry_run_transaction_is_read_only() -> None:
    engine = create_async_engine(TEST_DATABASE_URL)
    try:
        async with AsyncSession(engine) as session:
            await BugReportRetentionRepository(session).start_read_only()
            with pytest.raises(Exception, match="read-only"):
                await session.execute(text("CREATE TEMP TABLE x (a int)"))
            await session.rollback()
    finally:
        await engine.dispose()


@pytest.mark.parametrize("args", [(89, 365), (90, 364), (90.0, 365), (True, 365)])
async def test_cutoffs_refuse_below_the_floor(db_session: AsyncSession, args: tuple) -> None:  # type: ignore[type-arg]
    with pytest.raises(ValueError):
        await BugReportRetentionRepository(db_session).cutoffs(*args)


async def test_delete_batch_respects_limit_when_subquery_rescanned(
    db_session: AsyncSession, w: World
) -> None:
    made = [await report(db_session, w, created=(400 + i) * DAY, files=0) for i in range(6)]
    await force_rescanned_semijoin(db_session)

    cutoff = datetime.now(UTC) - timedelta(days=365)
    deleted = await BugReportRetentionRepository(db_session).delete_report_batch(cutoff, 2)
    assert deleted == 2
    assert len(await present(db_session, [m[0] for m in made])) == 4
