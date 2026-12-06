Status: READY

# Plan — ADM-065: Leave board-only PRs out of the release log changes

## Scope summary
Ticket scope: "`.github/scripts/release_log.py`: skip a PR whose title starts with `chore: board` or `chore: batch`
(case-insensitive, after the title cleanup)." and "`docs/release-log.md`: one line saying board/batch bookkeeping
PRs are not listed." Spec reference: `docs/spec-v1.md` §5.13 "`changes` = the PRs of the release (reported by CI, not
verified by the API)". CI-side only, no API change. Out of scope: grouping in admin-pan, copying the script to app
repos, any API change.

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | `chore: board — SIM-134.1 MERGED` and `chore: batch — 2026-11-30-1 DONE (ADM-032 MERGED #119)` are not in `changes`; `SIM-134.1: My devices bulk actions` and `chore: bump deps` still are | `tests/test_release_log_script.py::test_bookkeeping_prs_are_skipped` (new; asserts `is_bookkeeping` on the four titles, case variants and a title with leading zero-width/space junk) |
| 2 | Skip count printed in the summary line, no titles printed | `tests/test_release_log_script.py::test_summary_line_reports_skipped` (new, calls `main()` with `run`/`fetch_pr` monkeypatched, checks `capsys` has `2 board/batch PR(s) skipped` and no title text); or read of the diff for the `print` line |
| 3 | `docs/release-log.md` states the rule | read the new line under "Building `changes` from merged PRs" |
| 4 | `make check` green | run `make check` |

## Ming verification after merge
Optional manual run for simap `v0.2.18` (10 changes today, 1 of them `chore: board`) -> 9. Needs the script copied to
simap (follow-up), so not a merge gate.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `.github/scripts/release_log.py` | add `BOOKKEEPING_RE = re.compile(r"chore:\s*(board\|batch)\b", re.IGNORECASE)` after `TICKET_RE` (line 30) and `is_bookkeeping(pr)` (returns `BOOKKEEPING_RE.match(clean_title(pr.get("title") or "")) is not None`) next to `change_item`; in the `main` loop (lines 144-149) count and `continue` on bookkeeping PRs before `change_item`; extend the summary `print` (line 165) with `, N board/batch PR(s) skipped` (always printed, so format is stable). `change_item` itself stays unchanged. Keep the diff minimal (script is byte-identical in other repos) | criteria 1, 2 | no (not in High paths per `.claude/loop.config.md`; confirm at implement) |
| `tests/test_release_log_script.py` | two new tests (below) | criteria 1, 2 | no |
| `docs/release-log.md` | one line after line 72: "PRs whose title starts with `chore: board` or `chore: batch` (project bookkeeping) are not listed; the CI script skips them." | criterion 3 | no |

## Data model / migration
None.

## API contract
None.

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `test_release_log_script.py › test_bookkeeping_prs_are_skipped` | `is_bookkeeping` true for `chore: board — SIM-134.1 MERGED`, `chore: batch — 2026-11-30-1 DONE (ADM-032 MERGED #119)`, `Chore: Board — x`, ` chore: batch — x`; false for `SIM-134.1: My devices bulk actions`, `chore: bump deps`, `chore: boardroom`, `ADM-033: chore: board`; `change_item` still returns items for the two kept titles |
| `test_release_log_script.py › test_summary_line_reports_skipped` | `main()` with monkeypatched `rl.run` (tags, git log subjects with 3 PR numbers) and `rl.fetch_pr` (2 bookkeeping + 1 normal), `--out` in `tmp_path`: output file has 1 change; stdout contains the skip count 2 and none of the titles |

## Approach
1. Add regex and helper in `release_log.py`; wire the count in `main`. `clean_title` runs inside `is_bookkeeping`, so "after the title cleanup" holds (leading whitespace/zero-width removed).
2. Regex is anchored at the start (`re.match`) with `\b` after the word, so `chore: boardroom` and a mid-title `chore: board` are kept.
3. Tests, then the docs line. Run `make check`. R7: nothing else touched; R2-R4 unaffected (no schema, route or auth change).

## Specialist input used
None (fast lane).

## Assumptions
- Builds on `work/tickets/ADM-064/plan.md`, which is built first on this same branch and changes `TICKET_RE` in `release_log.py` from `{1,9}` to `{0,9}` (line 30). This plan inserts after that line and edits other lines only, so line numbers above may shift by the ADM-064 diff only (none expected: it is a one-line in-place edit); `tests/test_release_log_script.py` is also touched by ADM-064 (new test after line 59), so append new tests at the end of the file to avoid conflicts.
- Hotspot: `release_log.py`, `tests/test_release_log_script.py` shared with ADM-064; expect a rebase if they are not on the branch yet.
- Skip count is always printed (including 0) to keep one summary format.
- Separator is not required after `board`/`batch` beyond a word boundary, so `chore: board — …` and `chore: board: …` both match.

## Blocking questions
None.

## Split proposal
None.
