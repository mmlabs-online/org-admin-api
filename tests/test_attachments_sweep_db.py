"""Attachment sweep against the attachment table (ADM-030b): file-id matching, fail-closed
checks, write-ahead audit rows."""

import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cli import (
    EXIT_FAILURE,
    EXIT_OK,
    MSG_SWEEP_AUDIT_FAILED,
    MSG_SWEEP_AUDIT_INCOMPLETE,
    MSG_SWEEP_NO_OVERLAP,
    MSG_SWEEP_NO_OVERLAP_NOTE,
    amain,
)
from app.modules.attachments import drive as drive_mod
from app.modules.attachments.drive import GoogleDriveStore
from app.modules.attachments.errors import DriveErrorCode
from app.modules.attachments.store import StoredFile
from app.modules.attachments.sweep import SweepRefused, SweepService
from app.modules.audit.models import AuditLog
from app.modules.bug_reports import repository as repo_mod
from app.modules.bug_reports.attachment_sweep import DbReferenceChecker
from app.modules.bug_reports.models import BugReport, BugReportAttachment
from tests.auth_factories import make_login_app, make_login_user
from tests.fake_drive import FakeDrive, drive_settings

Scope = Callable[[], AbstractAsyncContextManager[AsyncSession]]

NOW = datetime.now(UTC)
OLD = NOW - timedelta(hours=100)
YOUNG = NOW - timedelta(hours=1)


@pytest.fixture(autouse=True)
def _no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(drive_mod, "_BACKOFF_BASE_SECONDS", 0.0)


@pytest.fixture
def fake() -> FakeDrive:
    return FakeDrive()


@pytest.fixture
async def store(fake: FakeDrive) -> AsyncIterator[GoogleDriveStore]:
    s = GoogleDriveStore(drive_settings(), fake.transport)
    yield s
    await s.aclose()


@pytest.fixture
async def report(db_session: AsyncSession) -> BugReport:
    app = await make_login_app(db_session, "ricotdin")
    user = await make_login_user(db_session)
    rep = BugReport(app_id=app.id, user_id=user.id, description="x")
    db_session.add(rep)
    await db_session.commit()
    return rep


def _scope(db_session: AsyncSession, fail_on: set[int] | None = None) -> Scope:
    """Like the real scope (commit releases a savepoint). `fail_on`: 1-based scope entries that
    raise instead, in call order (checker, started, finished)."""
    entries = 0

    @asynccontextmanager
    async def _s() -> AsyncIterator[AsyncSession]:
        nonlocal entries
        entries += 1
        if fail_on and entries in fail_on:
            raise RuntimeError("postgresql://admin:secret@db/org_admin")
        try:
            yield db_session
        except Exception:
            await db_session.rollback()
            raise

    return _s


async def _row(
    db_session: AsyncSession,
    report: BugReport,
    file_id: str,
    attachment_id: uuid.UUID | None = None,
    **overrides: Any,
) -> uuid.UUID:
    fields: dict[str, Any] = {
        "report_id": report.id,
        "drive_file_id": file_id,
        "content_type": "image/png",
        "size_bytes": 100,
        **overrides,
    }
    if attachment_id is not None:
        fields["id"] = attachment_id
    row = BugReportAttachment(**fields)
    db_session.add(row)
    await db_session.commit()
    return row.id


def _service(
    store: Any, db_session: AsyncSession, recorder: Any = None, hours: int = 48
) -> SweepService:
    return SweepService(
        store,
        DbReferenceChecker(_scope(db_session)),
        grace=timedelta(hours=hours),
        now=lambda: datetime.now(UTC),
        recorder=recorder,
    )


async def _audit(db_session: AsyncSession, action: str) -> list[AuditLog]:
    rows = await db_session.scalars(select(AuditLog).where(AuditLog.action == action))
    return list(rows.all())


async def _tracked(
    db_session: AsyncSession, fake: FakeDrive, folder: str, report: BugReport
) -> tuple[str, uuid.UUID]:
    """An aged Drive file with a live row."""
    attachment_id = uuid.uuid4()
    file_id = fake.add_file(parent=folder, attachment_id=attachment_id, created=OLD)
    await _row(db_session, report, file_id, attachment_id)
    return file_id, attachment_id


async def test_dry_run_lists_only_old_unreferenced(
    db_session: AsyncSession, fake: FakeDrive, store: GoogleDriveStore, report: BugReport
) -> None:
    folder = fake.add_folder("ricotdin")
    await _tracked(db_session, fake, folder, report)
    orphan = uuid.uuid4()
    fake.add_file(parent=folder, attachment_id=orphan, created=OLD)
    fake.add_file(parent=folder, attachment_id=uuid.uuid4(), created=YOUNG)
    result = await _service(store, db_session).run(apply=False, max_deletes=10)
    assert [c.attachment_id for c in result.candidates] == [orphan]
    assert fake.count("delete") == 0


async def test_apply_deletes_exactly_the_candidates(
    db_session: AsyncSession, fake: FakeDrive, store: GoogleDriveStore, report: BugReport
) -> None:
    folder = fake.add_folder("ricotdin")
    live_file, _ = await _tracked(db_session, fake, folder, report)
    orphan_file = fake.add_file(parent=folder, attachment_id=uuid.uuid4(), created=OLD)
    young_file = fake.add_file(parent=folder, attachment_id=uuid.uuid4(), created=YOUNG)
    result = await _service(store, db_session).run(apply=True, max_deletes=10)
    assert result.deleted == 1 and orphan_file not in fake.files
    assert {live_file, young_file} <= set(fake.files)


@pytest.mark.parametrize("duplicate_first", [True, False])
async def test_same_attachment_id_other_file_id_is_deleted_live_file_kept(
    db_session: AsyncSession,
    fake: FakeDrive,
    store: GoogleDriveStore,
    report: BugReport,
    duplicate_first: bool,
) -> None:
    folder = fake.add_folder("ricotdin")
    attachment_id = uuid.uuid4()
    files: list[str] = []
    for _ in range(2):
        files.append(fake.add_file(parent=folder, attachment_id=attachment_id, created=OLD))
    live, dup = (files[1], files[0]) if duplicate_first else (files[0], files[1])
    await _row(db_session, report, live, attachment_id)
    # The listing order of the fake follows insertion order; both orders are covered above.
    result = await _service(store, db_session).run(apply=True, max_deletes=10)
    assert result.deleted == 1 and result.mismatched == 0
    assert dup not in fake.files and live in fake.files


async def test_two_files_one_attachment_id_no_row_both_listed(
    db_session: AsyncSession, fake: FakeDrive, store: GoogleDriveStore
) -> None:
    folder = fake.add_folder("ricotdin")
    attachment_id = uuid.uuid4()
    for _ in range(2):
        fake.add_file(parent=folder, attachment_id=attachment_id, created=OLD)
    result = await _service(store, db_session).run(apply=False, max_deletes=10)
    assert len(result.candidates) == 2


async def test_file_deleted_at_row_does_not_protect_its_file(
    db_session: AsyncSession, fake: FakeDrive, store: GoogleDriveStore, report: BugReport
) -> None:
    folder = fake.add_folder("ricotdin")
    await _tracked(db_session, fake, folder, report)  # overlap, so apply is allowed
    attachment_id = uuid.uuid4()
    gone = fake.add_file(parent=folder, attachment_id=attachment_id, created=OLD)
    await _row(db_session, report, gone, attachment_id, file_deleted_at=NOW)
    result = await _service(store, db_session).run(apply=True, max_deletes=10)
    assert result.deleted == 1 and gone not in fake.files


async def test_live_file_id_with_other_attachment_id_is_kept_and_counted(
    db_session: AsyncSession, fake: FakeDrive, store: GoogleDriveStore, report: BugReport
) -> None:
    folder = fake.add_folder("ricotdin")
    file_id = fake.add_file(parent=folder, attachment_id=uuid.uuid4(), created=OLD)
    await _row(db_session, report, file_id, uuid.uuid4())
    result = await _service(store, db_session).run(apply=True, max_deletes=10)
    assert result.mismatched == 1 and result.candidates == [] and file_id in fake.files


class _InsertAfterListing:
    def __init__(self, inner: GoogleDriveStore, after: Callable[[], Any]) -> None:
        self._inner = inner
        self._after = after

    async def list_files(self) -> AsyncIterator[StoredFile]:
        async for stored in self._inner.list_files():
            yield stored
        await self._after()

    async def delete(self, file_id: str) -> None:
        await self._inner.delete(file_id)


async def test_row_committed_after_listing_keeps_its_file(
    db_session: AsyncSession, fake: FakeDrive, store: GoogleDriveStore, report: BugReport
) -> None:
    folder = fake.add_folder("ricotdin")
    await _tracked(db_session, fake, folder, report)
    attachment_id = uuid.uuid4()
    late = fake.add_file(parent=folder, attachment_id=attachment_id, created=OLD)

    async def _insert() -> None:
        await _row(db_session, report, late, attachment_id)

    result = await _service(_InsertAfterListing(store, _insert), db_session).run(
        apply=True, max_deletes=10
    )
    assert result.deleted == 0 and late in fake.files


async def test_checker_failing_on_second_chunk_deletes_nothing(
    db_session: AsyncSession,
    fake: FakeDrive,
    store: GoogleDriveStore,
    report: BugReport,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = fake.add_folder("ricotdin")
    await _tracked(db_session, fake, folder, report)
    fake.add_file(parent=folder, attachment_id=uuid.uuid4(), created=OLD)
    monkeypatch.setattr(repo_mod, "LIVE_FILES_CHUNK", 1)
    real = db_session.execute
    calls = 0

    async def _flaky(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("boom")
        return await real(*args, **kwargs)

    monkeypatch.setattr(db_session, "execute", _flaky)
    with pytest.raises(SweepRefused) as exc:
        await _service(store, db_session).run(apply=True, max_deletes=10)
    assert calls == 2 and exc.value.reason == "reference_check_failed"
    assert fake.count("delete") == 0


async def test_live_files_chunks(db_session: AsyncSession, report: BugReport) -> None:
    ids = {f"F{uuid.uuid4().hex}": uuid.uuid4() for _ in range(3)}
    for file_id, attachment_id in ids.items():
        await _row(db_session, report, file_id, attachment_id)
    original = repo_mod.LIVE_FILES_CHUNK
    repo_mod.LIVE_FILES_CHUNK = 1
    try:
        found = await repo_mod.BugReportAttachmentRepository(db_session).live_files(
            [*ids, "Fmissing"]
        )
    finally:
        repo_mod.LIVE_FILES_CHUNK = original
    assert found == ids


async def _cli(
    db_session: AsyncSession, fake: FakeDrive, *flags: str, fail_on: set[int] | None = None
) -> int:
    return await amain(
        ["attachments-sweep", *flags],
        settings=drive_settings(),
        session_scope=_scope(db_session, fail_on),
        drive_transport=fake.transport,
    )


async def test_apply_refused_when_no_listed_file_matches_a_row(
    db_session: AsyncSession, fake: FakeDrive, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = fake.add_folder("ricotdin")
    fake.add_file(parent=folder, attachment_id=uuid.uuid4(), created=OLD)
    assert await _cli(db_session, fake) == EXIT_OK
    out, _ = capsys.readouterr()
    assert "would delete 1" in out and MSG_SWEEP_NO_OVERLAP_NOTE in out
    assert await _cli(db_session, fake, "--apply") == EXIT_FAILURE
    assert capsys.readouterr().err.strip() == MSG_SWEEP_NO_OVERLAP
    assert fake.count("delete") == 0
    assert await _audit(db_session, "attachment_sweep.started") == []


async def test_overlap_with_one_live_file_allows_apply(
    db_session: AsyncSession, fake: FakeDrive, report: BugReport
) -> None:
    folder = fake.add_folder("ricotdin")
    await _tracked(db_session, fake, folder, report)
    fake.add_file(parent=folder, attachment_id=uuid.uuid4(), created=OLD)
    assert await _cli(db_session, fake, "--apply") == EXIT_OK
    assert fake.count("delete") == 1


async def _orphan_run(
    db_session: AsyncSession, fake: FakeDrive, report: BugReport, orphans: int = 2
) -> None:
    folder = fake.add_folder("ricotdin")
    await _tracked(db_session, fake, folder, report)
    for _ in range(orphans):
        fake.add_file(parent=folder, attachment_id=uuid.uuid4(), created=OLD)


async def test_started_row_failure_deletes_nothing(
    db_session: AsyncSession, fake: FakeDrive, report: BugReport, capsys: pytest.CaptureFixture[str]
) -> None:
    await _orphan_run(db_session, fake, report)
    assert await _cli(db_session, fake, "--apply", fail_on={2}) == EXIT_FAILURE
    out, err = capsys.readouterr()
    assert err.strip() == MSG_SWEEP_AUDIT_FAILED
    assert "postgresql" not in out + err and "secret" not in out + err
    assert fake.count("delete") == 0


async def test_apply_writes_started_and_finished_rows(
    db_session: AsyncSession, fake: FakeDrive, report: BugReport
) -> None:
    await _orphan_run(db_session, fake, report)
    assert await _cli(db_session, fake, "--apply") == EXIT_OK
    (started,) = await _audit(db_session, "attachment_sweep.started")
    (finished,) = await _audit(db_session, "attachment_sweep.finished")
    assert started.actor_kind == "system" and started.actor_label == "system:cli"
    assert started.changes is not None and finished.changes is not None
    assert started.changes["candidates"] == 2 and started.changes["max_deletes"] == 100
    assert started.changes["grace_hours"] == 48
    assert finished.changes["deleted"] == 2 and finished.changes["error_code"] is None
    assert started.changes["run_id"] == finished.changes["run_id"]
    blob = str(started.changes) + str(finished.changes)
    assert not [f for f in fake.files if f in blob]


async def test_drive_failure_on_second_delete_records_deleted_1(
    db_session: AsyncSession, fake: FakeDrive, report: BugReport, capsys: pytest.CaptureFixture[str]
) -> None:
    await _orphan_run(db_session, fake, report)
    fake.queue("delete", 204, 400)
    assert await _cli(db_session, fake, "--apply") == EXIT_FAILURE
    out, err = capsys.readouterr()
    assert out.count("deleted attachment") == 1 and "Drive" in err
    (finished,) = await _audit(db_session, "attachment_sweep.finished")
    assert finished.changes is not None
    assert finished.changes["deleted"] == 1
    assert finished.changes["error_code"] == DriveErrorCode.REJECTED.value


async def test_non_drive_exception_records_partial_count(
    db_session: AsyncSession, fake: FakeDrive, store: GoogleDriveStore, report: BugReport
) -> None:
    from app.modules.bug_reports.attachment_sweep import AuditSweepRecorder

    await _orphan_run(db_session, fake, report)
    calls = 0

    class _Store(_InsertAfterListing):
        async def delete(self, file_id: str) -> None:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("boom")
            await super().delete(file_id)

    async def _noop() -> None:
        return None

    recorder = AuditSweepRecorder(_scope(db_session), grace_hours=48, max_deletes=100)
    with pytest.raises(RuntimeError):
        await _service(_Store(store, _noop), db_session, recorder).run(apply=True, max_deletes=10)
    (finished,) = await _audit(db_session, "attachment_sweep.finished")
    assert finished.changes is not None
    assert finished.changes["deleted"] == 1 and finished.changes["error_code"] == "unexpected"


async def test_dry_run_and_zero_candidates_write_no_audit_row(
    db_session: AsyncSession, fake: FakeDrive, report: BugReport
) -> None:
    await _orphan_run(db_session, fake, report)
    assert await _cli(db_session, fake) == EXIT_OK
    assert await _audit(db_session, "attachment_sweep.started") == []
    fake2 = FakeDrive()
    folder = fake2.add_folder("ricotdin")
    await _tracked(db_session, fake2, folder, report)
    assert await _cli(db_session, fake2, "--apply") == EXIT_OK
    assert await _audit(db_session, "attachment_sweep.started") == []
    assert await _audit(db_session, "attachment_sweep.finished") == []


async def test_finished_row_failure_exits_1_after_printing_the_deleted_lines(
    db_session: AsyncSession, fake: FakeDrive, report: BugReport, capsys: pytest.CaptureFixture[str]
) -> None:
    await _orphan_run(db_session, fake, report)
    assert await _cli(db_session, fake, "--apply", fail_on={3}) == EXIT_FAILURE
    out, err = capsys.readouterr()
    assert out.count("deleted attachment") == 2 and "deleted 2" in out
    assert err.strip() == MSG_SWEEP_AUDIT_INCOMPLETE
    assert fake.count("delete") == 2
