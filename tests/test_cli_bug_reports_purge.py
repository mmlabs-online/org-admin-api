"""ADM-031: `bug-reports-purge` CLI: dry-run default, output, exit codes, no ids or content."""

import json
import logging
import re
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.cli import (
    BUG_REPORTS_PURGE_USAGE,
    MSG_BUG_REPORTS_PURGE_FAILED,
    MSG_BUG_REPORTS_PURGE_INCOMPLETE,
    MSG_DB_ECHO,
    amain,
)
from app.core.config import Settings
from app.modules.attachments import drive as drive_mod
from app.modules.attachments.drive import GoogleDriveStore
from app.modules.audit.models import AuditLog
from app.modules.bug_reports.models import BugReportAttachment
from app.modules.bug_reports.retention import BugReportRetentionRepository
from tests.fake_drive import FakeDrive, drive_settings
from tests.test_bug_reports_retention import DAY, World, live, report, w  # noqa: F401

Scope = Callable[[], AbstractAsyncContextManager[AsyncSession]]

APPLY_LINES = [
    re.compile(
        r"^bug_report_attachments: deleted (\d+), failed (\d+), pending (\d+), skipped (\d+)"
        r" \(done before \S+ or created before \S+\)$"
    ),
    re.compile(r"^bug_reports: deleted (\d+), kept (\d+) \(created before \S+\)$"),
]


def _scope(db_session: AsyncSession) -> Scope:
    @asynccontextmanager
    async def _s() -> AsyncIterator[AsyncSession]:
        try:
            yield db_session
        except Exception:
            await db_session.rollback()
            raise

    return _s


@asynccontextmanager
async def _never() -> AsyncIterator[AsyncSession]:
    raise AssertionError("session scope must not be entered")
    yield  # pragma: no cover


@asynccontextmanager
async def _failing() -> AsyncIterator[AsyncSession]:
    raise OperationalError(
        "DELETE FROM bug_reports", {}, Exception("postgresql://admin:secret@db/org_admin")
    )
    yield  # pragma: no cover


async def _run(db_session: AsyncSession, w: World, *argv: str) -> int:  # noqa: F811
    return await amain(
        ["bug-reports-purge", *argv],
        settings=drive_settings(),
        session_scope=_scope(db_session),
        attachment_store=w.store,
    )


@pytest.fixture
def read_write_dry_run(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_op(self: BugReportRetentionRepository) -> None:
        return None

    monkeypatch.setattr(BugReportRetentionRepository, "start_read_only", no_op)


async def test_default_is_a_dry_run(
    db_session: AsyncSession,
    w: World,  # noqa: F811
    read_write_dry_run: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    done = await report(db_session, w, done=100 * DAY)
    await report(db_session, w, created=400 * DAY, files=0)
    assert await _run(db_session, w) == 0
    out, err = capsys.readouterr()
    lines = out.splitlines()
    assert err == ""
    assert re.fullmatch(
        r"bug_report_attachments: would delete 1 \(done before \S+ or created before \S+\)",
        lines[0],
    )
    assert re.fullmatch(r"bug_reports: would delete 1 \(created before \S+\)", lines[1])
    assert lines[2] == "dry-run: nothing was deleted"
    assert await live(db_session, done[1]) == set(done[1])
    assert len(w.fake.requests) == 0


async def test_apply_prints_counts(
    db_session: AsyncSession,
    w: World,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    await report(db_session, w, done=100 * DAY)
    await report(db_session, w, created=400 * DAY, files=0)
    assert await _run(db_session, w, "--apply") == 0
    out, err = capsys.readouterr()
    first, second = (p.match(line) for p, line in zip(APPLY_LINES, out.splitlines(), strict=True))
    assert first and first.groups() == ("1", "0", "0", "0")
    assert second and second.groups() == ("1", "0")
    assert err == ""


async def test_output_has_no_ids_or_content(
    db_session: AsyncSession,
    w: World,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    ok_id, ok_files = await report(db_session, w, done=100 * DAY)
    bad_id, bad_files = await report(db_session, w, done=100 * DAY)
    w.fake.queue("delete", 400)
    found = await db_session.execute(
        select(BugReportAttachment.drive_file_id).where(
            BugReportAttachment.id.in_(ok_files + bad_files)
        )
    )
    secrets = [str(ok_id), str(bad_id), "SENTINEL-DESCRIPTION", w.user.email, *found.scalars()]
    code = await _run(db_session, w, "--apply")
    assert code == 1
    out, err = capsys.readouterr()
    assert out.splitlines()[-1] == "drive errors: rejected=1"
    assert err == MSG_BUG_REPORTS_PURGE_INCOMPLETE + "\n"
    audits = json.dumps(
        [a.changes for a in (await db_session.scalars(select(AuditLog))).all()], default=str
    )
    haystack = out + err + caplog.text + audits
    for secret in secrets:
        assert secret not in haystack
    assert "@" not in haystack and "Traceback" not in haystack


@pytest.mark.parametrize(
    "argv",
    [["--dry-run"], ["--app", "x"], ["--help"], ["--bogus"], ["--appl"], ["--apply", "x"]],
)
async def test_usage_errors(capsys: pytest.CaptureFixture[str], argv: list[str]) -> None:
    code = await amain(["bug-reports-purge", *argv], settings=Settings(), session_scope=_never)
    assert code == 64
    out, err = capsys.readouterr()
    assert out == "" and err == BUG_REPORTS_PURGE_USAGE + "\n"


async def test_failure_lines_and_owned_store_is_closed(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    closed: list[bool] = []
    real = GoogleDriveStore.aclose

    async def spy(self: GoogleDriveStore) -> None:
        closed.append(True)
        await real(self)

    monkeypatch.setattr(GoogleDriveStore, "aclose", spy)
    monkeypatch.setattr(drive_mod, "_BACKOFF_BASE_SECONDS", 0.0)
    fake = FakeDrive()
    code = await amain(
        ["bug-reports-purge", "--apply"],
        settings=drive_settings(),
        session_scope=_failing,
        drive_transport=fake.transport,
    )
    assert code == 1 and closed == [True]
    out, err = capsys.readouterr()
    assert out == "" and err == MSG_BUG_REPORTS_PURGE_FAILED + "\n"
    assert "postgresql" not in err and "secret" not in err
    code = await amain(["bug-reports-purge"], settings=Settings(db_echo=True), session_scope=_never)
    assert code == 1
    assert capsys.readouterr().err == MSG_DB_ECHO + "\n"


async def test_apply_without_drive_keys_exits_one_and_dry_run_never_builds_a_store(
    db_session: AsyncSession,
    w: World,  # noqa: F811
    read_write_dry_run: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    await report(db_session, w, done=100 * DAY)
    args = ["bug-reports-purge"]
    code = await amain(args, settings=Settings(), session_scope=_scope(db_session))
    assert code == 0
    code = await amain([*args, "--apply"], settings=Settings(), session_scope=_scope(db_session))
    assert code == 1
    assert MSG_BUG_REPORTS_PURGE_INCOMPLETE in capsys.readouterr().err


async def test_sweep_after_full_purge_has_nothing_to_do(
    db_session: AsyncSession,
    w: World,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    await report(db_session, w, created=400 * DAY, files=2)
    await report(db_session, w, done=100 * DAY)
    assert await _run(db_session, w, "--apply") == 0
    capsys.readouterr()
    assert w.fake.files.keys() == {next(iter(w.fake.files))}  # only the root folder is left
    code = await amain(
        ["attachments-sweep", "--apply"],
        settings=drive_settings(),
        session_scope=_scope(db_session),
        attachment_store=w.store,
    )
    out, err = capsys.readouterr()
    assert code == 0 and err == ""
    assert "deleted 0" in out
