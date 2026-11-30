"""Sweep of untracked Drive files (ADM-027, ADR-0018). Fails closed: nothing is deleted unless
every safety rail holds. Permanent deletes only touch files this service created (marker in
`appProperties`, listed under its own root) that are older than the grace period and that no
attachment row references."""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from app.modules.attachments.errors import DriveError, DriveErrorCode
from app.modules.attachments.store import AttachmentStore

MIN_GRACE = timedelta(hours=24)
DEFAULT_GRACE_HOURS = 48
DEFAULT_MAX_DELETES = 100


class ReferenceChecker(Protocol):
    async def live_files(self, file_ids: Collection[str]) -> Mapping[str, UUID]:
        """Drive file id -> attachment id, for the ids a live attachment row points at."""
        ...


class SweepRecorder(Protocol):
    """Write-ahead audit of an `--apply` run (R4): Drive and Postgres cannot share a transaction."""

    async def started(self, candidates: int) -> None: ...

    async def finished(self, deleted: int, error: str | None) -> None: ...


class SweepRefused(Exception):
    """`reason` is one of: no_reference_checker, reference_check_failed, no_overlap, too_many,
    audit_failed."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class SweepItem:
    attachment_id: UUID
    app_key: str | None
    age_hours: int


@dataclass
class SweepResult:
    scanned: int = 0
    skipped: int = 0
    candidates: list[SweepItem] = field(default_factory=list)
    deleted: int = 0
    references_checked: bool = False
    mismatched: int = 0  # kept: a live row owns the file but the attachment ids differ
    no_overlap: bool = False  # dry run only: no aged file matches a row (wrong database?)
    audit_incomplete: bool = False  # the `finished` audit row could not be written
    error_code: DriveErrorCode | None = None  # never a file id


class SweepService:
    def __init__(
        self,
        store: AttachmentStore,
        checker: ReferenceChecker | None,
        *,
        grace: timedelta,
        now: Callable[[], datetime],
        recorder: SweepRecorder | None = None,
    ) -> None:
        if grace < MIN_GRACE:
            raise ValueError("grace is below the 24 h floor")
        self._store = store
        self._checker = checker
        self._grace = grace
        self._now = now
        self._recorder = recorder

    async def run(self, *, apply: bool, max_deletes: int) -> SweepResult:
        if apply and self._checker is None:
            raise SweepRefused("no_reference_checker")
        result = SweepResult(references_checked=self._checker is not None)
        now = self._now()
        old: dict[str, SweepItem] = {}  # keyed by Drive file id: attachment ids can repeat
        async for stored in self._store.list_files():
            result.scanned += 1
            if stored.attachment_id is None:
                result.skipped += 1
                continue
            age = now - stored.created_at
            if age < self._grace:
                continue
            old[stored.file_id] = SweepItem(
                stored.attachment_id, stored.app_key, int(age.total_seconds() // 3600)
            )
        # Order: list, then check, then delete. A check before the listing would miss the rows of
        # files that are listed later.
        matched = 0
        if self._checker is not None and old:
            try:
                live = await self._checker.live_files(list(old))
            except Exception:
                raise SweepRefused("reference_check_failed") from None
            for file_id, row_attachment_id in live.items():
                item = old.pop(file_id, None)
                if item is None:
                    continue
                matched += 1
                if row_attachment_id != item.attachment_id:
                    result.mismatched += 1
        result.candidates = list(old.values())
        if old and matched == 0 and self._checker is not None:
            if apply:
                raise SweepRefused("no_overlap")
            result.no_overlap = True
        if not apply:
            return result
        if len(old) > max_deletes:
            raise SweepRefused("too_many")
        if not old:
            return result
        recorder = self._recorder
        if recorder is not None:
            try:
                await recorder.started(len(old))
            except Exception:
                raise SweepRefused("audit_failed") from None
        error: str | None = None
        try:
            for file_id in old:
                try:
                    await self._store.delete(file_id)
                except DriveError as exc:
                    result.error_code = exc.code
                    error = exc.code.value
                    break
                result.deleted += 1
        except BaseException:
            error = "unexpected"
            raise
        finally:
            if recorder is not None:
                try:
                    await recorder.finished(result.deleted, error)
                except Exception:
                    result.audit_incomplete = True  # never masks the original exception
        return result
