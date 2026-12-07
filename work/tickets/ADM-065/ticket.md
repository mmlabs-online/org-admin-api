# ADM-065: Leave board-only PRs out of the release log changes

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P3 |
| Size | XS |
| Areas | — |
| Gate | none |
| Depends on | ADM-064 (same script; avoids two conflicting copies) |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-06 |
| Claimed by | — |
| PR | — |

## Goal
The project-kit merges bookkeeping PRs (`chore: board — …`, `chore: batch — …`) that only move tickets on
the board. They clutter a release's change list and duplicate the real feature PR's ticket id; leave them out.

## Scope reference
- `docs/spec-v1.md` §5.13: `changes` = the PRs of the release (reported by CI, not verified by the API).
- `docs/release-log.md` "Building `changes` from merged PRs" (ADM-037) and `.github/scripts/release_log.py`
  (solo 2026-12-06). CI-side only: no API change.

## Scope
- `.github/scripts/release_log.py`: skip a PR whose title starts with `chore: board` or `chore: batch`
  (case-insensitive, after the title cleanup).
- `docs/release-log.md`: one line saying board/batch bookkeeping PRs are not listed.

## Out of scope
- Grouping changes by feature or ticket in admin-pan (a separate admin-pan ticket if wanted).
- Copying the script to the app repos (follow-up, together with ADM-064's copy).
- Any API change.

## Acceptance criteria
- [ ] `chore: board — SIM-134.1 MERGED` and `chore: batch — 2026-11-30-1 DONE (ADM-032 MERGED #119)` are
      not in `changes`; `SIM-134.1: My devices bulk actions` and `chore: bump deps` still are.
- [ ] The skip count is printed in the script's summary line (no titles printed).
- [ ] `docs/release-log.md` states the rule.
- [ ] `make check` green.

## Technical notes
- Files: `.github/scripts/release_log.py` (`change_item` or the loop in `main`),
  `tests/test_release_log_script.py`, `docs/release-log.md`.
- Same script file must stay byte-identical in every app repo; the copy is the follow-up PRs.

## Test plan
- Unit: titles above in `test_release_log_script.py`.
- Manual: run the script for simap `v0.2.18` (10 changes today, 1 of them `chore: board`) → 9.

## Notes / answers from Ming
- Plan approved (2026-12-06, batch 2026-12-06-1): Ming said "chạy luôn" (run it now) for the batch; Gate `none`, no blocking questions.
- 2026-12-06 (chat): Ming agreed to create this ticket.

## Handoff
- 2026-12-06 (claude, batch 2026-12-06-1): plan (planner, sonnet) → implement attempt 1 (implementer, 6751dfe) → review PASS (reviewer, sonnet; full pytest 4751 passed) + security review PASS (appsec-engineer, no 🔴/🟡; accepted-as-designed note: a real change titled `chore: board…` is left out). Agent calls: 4. Shared PR with ADM-064; Ming merges. Follow-ups: copy `release_log.py` to the app repos (with ADM-064); optional file-based skip (only PRs touching `work/**`).
