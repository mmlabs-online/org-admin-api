"""Database side of the attachment sweep (ADM-030b, ADR-0018 §8): the reference checker over
`bug_report_attachments` and the write-ahead audit rows. Kept here so `attachments/` has no ORM."""

import uuid
from collections.abc import Callable, Collection
from contextlib import AbstractAsyncContextManager

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.actions import AuditAction
from app.modules.audit.context import AuditContext
from app.modules.audit.service import AuditLogger
from app.modules.bug_reports.repository import BugReportAttachmentRepository
from app.modules.rbac.actor import SYSTEM_CLI

SessionScope = Callable[[], AbstractAsyncContextManager[AsyncSession]]


class DbReferenceChecker:
    """Opens the scope per call and closes it before returning, so no connection is held while
    the sweep talks to Drive. The session never commits: it only reads."""

    def __init__(self, scope: SessionScope) -> None:
        self._scope = scope

    async def live_files(self, file_ids: Collection[str]) -> dict[str, uuid.UUID]:
        async with self._scope() as session:
            return await BugReportAttachmentRepository(session).live_files(list(file_ids))


class AuditSweepRecorder:
    """Two counts-only rows per `--apply` run (no Drive ids), each its own short transaction:
    `started` is committed before the first delete, `finished` after the last."""

    def __init__(self, scope: SessionScope, *, grace_hours: int, max_deletes: int) -> None:
        self._scope = scope
        self._grace_hours = grace_hours
        self._max_deletes = max_deletes
        self._run_id = str(uuid.uuid4())

    async def started(self, candidates: int) -> None:
        await self._write(
            AuditAction.ATTACHMENT_SWEEP_STARTED,
            {
                "run_id": self._run_id,
                "grace_hours": self._grace_hours,
                "max_deletes": self._max_deletes,
                "candidates": candidates,
            },
        )

    async def finished(self, deleted: int, error: str | None) -> None:
        await self._write(
            AuditAction.ATTACHMENT_SWEEP_FINISHED,
            {"run_id": self._run_id, "deleted": deleted, "error_code": error},
        )

    async def _write(self, action: AuditAction, changes: dict[str, str | int | None]) -> None:
        async with self._scope() as session:
            await AuditLogger(session).record(
                action, actor=SYSTEM_CLI, ctx=AuditContext.NONE, changes=changes
            )
            await BugReportAttachmentRepository(session).commit()
