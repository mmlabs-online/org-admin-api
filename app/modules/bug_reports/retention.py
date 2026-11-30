"""Bug report retention purge (ADM-031, spec §5.12 Retention, ADR-0023). CLI-only: imported by
`app/cli.py` alone.

Two rules share one predicate. A screenshot is deleted in Drive (for good) and its row marked
`file_deleted_at` 90 days after the report was marked done (`handled_at`; a reopen clears it) or
365 days after the report was created. A report is deleted 365 days after creation, with its
rows, but only once none of its files is still live in Drive. Counts, cutoffs and error codes
are the only things ever returned or recorded: no content, Drive ids or emails (R5, R11).
"""

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, cast

from sqlalchemy import ColumnElement, CursorResult, and_, delete, exists, func, or_, select, text
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attachments.errors import DriveError, DriveErrorCode
from app.modules.attachments.store import AttachmentStore
from app.modules.audit.actions import AuditAction
from app.modules.audit.context import AuditContext
from app.modules.audit.service import AuditLogger
from app.modules.bug_reports.models import BugReport, BugReportAttachment
from app.modules.rbac.actor import SYSTEM_CLI

ATTACHMENT_DAYS = 90
REPORT_DAYS = 365
BATCH_SIZE = 500
DRIVE_TIMEOUT_SECONDS = 15.0
MAX_CONSECUTIVE_UNAVAILABLE = 3

_STOP_AT_ONCE = {DriveErrorCode.AUTH_FAILED, DriveErrorCode.NOT_CONFIGURED}
_TRANSIENT = {DriveErrorCode.UNAVAILABLE, DriveErrorCode.RATE_LIMITED}


@dataclass(frozen=True)
class RetentionResult:
    cutoff_done: datetime
    cutoff_created: datetime
    files: int  # deleted in Drive and marked; on a dry run, files that would be
    files_failed: int = 0  # Drive refused this file
    files_pending: int = 0  # not attempted: Drive off or the phase stopped
    files_skipped: int = 0  # report locked, reopened or already handled when its turn came
    reports: int = 0  # deleted; on a dry run, reports that would be
    reports_kept: int = 0  # past the retention and still present at the end
    drive_errors: dict[str, int] = field(default_factory=dict)

    @property
    def incomplete(self) -> bool:
        return self.files_failed + self.files_pending > 0


def _due(c90: datetime, c365: datetime) -> ColumnElement[bool]:
    """A live file of a report done before `c90` or created before `c365` (strict `<`)."""
    return and_(
        BugReportAttachment.file_deleted_at.is_(None),
        or_(BugReport.handled_at < c90, BugReport.created_at < c365),
    )


class BugReportRetentionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def start_read_only(self) -> None:
        """Must be the first statement of the transaction (dry run)."""
        await self.session.execute(text("SET TRANSACTION READ ONLY"))

    async def set_lock_timeout(self) -> None:
        await self.session.execute(text("SET LOCAL lock_timeout = '2s'"))

    async def cutoffs(self, attachment_days: int, report_days: int) -> tuple[datetime, datetime]:
        """Both cutoffs on the database clock; refuses anything below the floors."""
        if (
            type(attachment_days) is not int
            or type(report_days) is not int
            or attachment_days < ATTACHMENT_DAYS
            or report_days < REPORT_DAYS
        ):
            raise ValueError("retention age is below the minimum")
        row = (
            await self.session.execute(
                text("SELECT now() - make_interval(days => :a), now() - make_interval(days => :r)"),
                {"a": attachment_days, "r": report_days},
            )
        ).one()
        return cast(datetime, row[0]), cast(datetime, row[1])

    async def count_due_files(self, c90: datetime, c365: datetime) -> int:
        query = (
            select(func.count())
            .select_from(BugReportAttachment)
            .join(BugReport, BugReport.id == BugReportAttachment.report_id)
            .where(_due(c90, c365))
        )
        return int(await self.session.scalar(query) or 0)

    async def count_old_reports(self, c365: datetime) -> int:
        query = select(func.count()).select_from(BugReport).where(BugReport.created_at < c365)
        return int(await self.session.scalar(query) or 0)

    async def due_attachment_ids(self, c90: datetime, c365: datetime) -> list[uuid.UUID]:
        """Read once, so a file that fails cannot be picked again in the same run."""
        query = (
            select(BugReportAttachment.id)
            .join(BugReport, BugReport.id == BugReportAttachment.report_id)
            .where(_due(c90, c365))
            .order_by(BugReportAttachment.id)
        )
        return list((await self.session.scalars(query)).all())

    async def lock_due(self, attachment_id: uuid.UUID, c90: datetime, c365: datetime) -> str | None:
        """Re-check the predicate and lock the report with FOR NO KEY UPDATE (the lock a reopen
        takes). Returns the Drive file id, or None when the file is no longer due or its report
        is locked by someone else. Only a column: never report content."""
        query = (
            select(BugReportAttachment.drive_file_id)
            .join(BugReport, BugReport.id == BugReportAttachment.report_id)
            .where(BugReportAttachment.id == attachment_id, _due(c90, c365))
            .with_for_update(of=BugReport, key_share=True, skip_locked=True)
        )
        return await self.session.scalar(query)

    async def mark_deleted(self, attachment_id: uuid.UUID) -> None:
        """Leaves `bug_reports.updated_at` (the ETag) alone."""
        await self.session.execute(
            sql_update(BugReportAttachment)
            .where(
                BugReportAttachment.id == attachment_id,
                BugReportAttachment.file_deleted_at.is_(None),
            )
            .values(file_deleted_at=func.now())
            .execution_options(synchronize_session=False)
        )

    async def delete_report_batch(self, c365: datetime, batch: int) -> int:
        """Delete up to `batch` of the oldest reports without a live file; attachment rows go by
        cascade. Skips reports another transaction holds."""
        live_file = exists().where(
            BugReportAttachment.report_id == BugReport.id,
            BugReportAttachment.file_deleted_at.is_(None),
        )
        # MATERIALIZED: select and lock the ids once; an inlined subquery could be rescanned per
        # outer row and return the next live rows each time (BUG-001).
        batch_ids = (
            select(BugReport.id)
            .where(BugReport.created_at < c365, ~live_file)
            .order_by(BugReport.created_at, BugReport.id)
            .limit(batch)
            .with_for_update(skip_locked=True)
            .cte("batch")
            .prefix_with("MATERIALIZED")
        )
        stmt = delete(BugReport).where(BugReport.id.in_(select(batch_ids.c.id)))
        result = await self.session.execute(stmt.execution_options(synchronize_session=False))
        return int(cast(CursorResult[Any], result).rowcount)

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()


class BugReportRetentionService:
    def __init__(self, session: AsyncSession, *, batch_size: int = BATCH_SIZE) -> None:
        self.repo = BugReportRetentionRepository(session)
        self.audit = AuditLogger(session)
        self.batch_size = batch_size

    async def run(self, store: AttachmentStore | None, *, apply: bool) -> RetentionResult:
        """One pair of cutoffs for the whole run. A dry run only counts, in a READ ONLY
        transaction that the caller's scope rolls back, and never touches `store`."""
        repo = self.repo
        if not apply:
            await repo.start_read_only()
            c90, c365 = await repo.cutoffs(ATTACHMENT_DAYS, REPORT_DAYS)
            return RetentionResult(
                c90,
                c365,
                await repo.count_due_files(c90, c365),
                reports=await repo.count_old_reports(c365),
            )
        if store is None:
            raise ValueError("a store is required to apply")
        c90, c365 = await repo.cutoffs(ATTACHMENT_DAYS, REPORT_DAYS)
        await repo.commit()  # nothing written; ends the snapshot before the first file
        files = await self._purge_files(store, c90, c365)
        reports = await self._purge_reports(c365)
        kept = await repo.count_old_reports(c365)
        await repo.commit()
        return RetentionResult(
            c90,
            c365,
            files.deleted,
            files_failed=files.failed,
            files_pending=files.pending,
            files_skipped=files.skipped,
            reports=reports,
            reports_kept=kept,
            drive_errors=files.errors,
        )

    async def _purge_files(
        self, store: AttachmentStore, c90: datetime, c365: datetime
    ) -> "_FilePhase":
        repo = self.repo
        phase = _FilePhase()
        ids = await repo.due_attachment_ids(c90, c365)
        await repo.commit()
        if not store.configured:
            phase.pending = len(ids)
            return phase
        consecutive = 0
        for index, attachment_id in enumerate(ids):
            try:
                if await self._purge_file(store, attachment_id, c90, c365):
                    phase.deleted += 1
                else:
                    phase.skipped += 1
                consecutive = 0
            except DriveError as exc:
                await repo.rollback()
                phase.failed += 1
                code = exc.code
                phase.errors[code.value] = phase.errors.get(code.value, 0) + 1
                consecutive = consecutive + 1 if code in _TRANSIENT else 0
                if code in _STOP_AT_ONCE or consecutive >= MAX_CONSECUTIVE_UNAVAILABLE:
                    phase.pending = len(ids) - index - 1
                    return phase
        return phase

    async def _purge_file(
        self, store: AttachmentStore, attachment_id: uuid.UUID, c90: datetime, c365: datetime
    ) -> bool:
        """True when the file was deleted and marked; False when it was no longer due."""
        repo = self.repo
        await repo.set_lock_timeout()
        file_id = await repo.lock_due(attachment_id, c90, c365)
        if file_id is None:
            await repo.commit()
            return False
        # The report lock is held across the Drive call on purpose: without it a report
        # reopened between the check and the delete would lose its files for good. Drive
        # first, mark second: a crash in between leaves the row live and the next run's 404
        # (already gone is success) marks it.
        try:
            async with asyncio.timeout(DRIVE_TIMEOUT_SECONDS):
                await store.delete(file_id)
        except TimeoutError:
            raise DriveError(DriveErrorCode.UNAVAILABLE) from None
        await repo.mark_deleted(attachment_id)
        await self.audit.record(
            AuditAction.BUG_REPORT_ATTACHMENTS_PURGED,
            actor=SYSTEM_CLI,
            ctx=AuditContext.NONE,
            changes={
                "cutoff_done": c90.isoformat(),
                "cutoff_created": c365.isoformat(),
                "deleted": 1,
            },
        )
        await repo.commit()
        return True

    async def _purge_reports(self, c365: datetime) -> int:
        repo = self.repo
        total = 0
        while True:
            await repo.set_lock_timeout()
            deleted = await repo.delete_report_batch(c365, self.batch_size)
            if deleted > 0:  # raises before commit on failure: the batch rolls back with it
                await self.audit.record(
                    AuditAction.BUG_REPORTS_PURGED,
                    actor=SYSTEM_CLI,
                    ctx=AuditContext.NONE,
                    changes={
                        "cutoff": c365.isoformat(),
                        "retention_days": REPORT_DAYS,
                        "deleted": deleted,
                    },
                )
            await repo.commit()
            total += deleted
            # A short batch can also mean SKIP LOCKED skipped rows another transaction holds:
            # the run then ends early. Re-running is safe.
            if deleted < self.batch_size:
                return total


@dataclass
class _FilePhase:
    deleted: int = 0
    failed: int = 0
    pending: int = 0
    skipped: int = 0
    errors: dict[str, int] = field(default_factory=dict)
