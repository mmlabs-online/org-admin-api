Status: READY

# Plan — ADM-064: Accept one-letter ticket ids (F-005, T-012) in release changes

## Scope summary
Ticket scope: "New grammar: `^[A-Z][A-Z0-9]{0,9}-[0-9]{1,6}[a-z]?$` (prefix 1–10 chars), on the release write
(`app/modules/releases/write_schemas.py`)", the same grammar in `.github/scripts/release_log.py` (`TICKET_RE`), and
spec §5.13 OQ45 + `docs/release-log.md` updated. Amends the OQ45 grammar (Ming, 2026-12-06, chat; recorded in
ticket Notes). Out of scope: copying the script to other repos, other field rules, migration.

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | PUT release accepts `F-005`, `T-012`; still accepts `ADM-012`, `USR-05a`, `BUG-003` | `tests/test_release_write_schemas.py::test_ticket_id_and_risk_formats` (ok list) and `tests/test_releases_write_api.py::test_ticket_id_one_letter_prefix_201` (201) |
| 2 | 422 for `f-005`, `-005`, `F005`, `F-`, 11-char prefix, 7-digit number | same schema test (bad list); API test `f-005` -> 422 |
| 3 | `release_log.py`: `F-005.2: wardrobe filters` -> `F-005`; `T-012: tidy` -> `T-012`; `bump deps` -> none; body passes `ReleasePut` | `tests/test_release_log_script.py::test_change_item_one_letter_ticket_ids` (new); existing `test_body_is_accepted_by_the_release_write` extended |
| 4 | spec §5.13 OQ45 and `docs/release-log.md` show new grammar | `grep -n "A-Z0-9\]{0,9}" docs/spec-v1.md` (lines 257 and 532) and read of `docs/release-log.md` line 52 |
| 5 | `make check` green | run `make check` |

## Ming verification after merge
None.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/modules/releases/write_schemas.py` | line 47: `_TICKET_ID = re.compile(r"[A-Z][A-Z0-9]{0,9}-[0-9]{1,6}[a-z]?")`; the message at line 102 ("must look like ABC-123") stays | new grammar | no |
| `.github/scripts/release_log.py` | line 30 only: `{1,9}` -> `{0,9}` in `TICKET_RE`. No other change (script is copied byte-identical to other repos) | same grammar in CI script | no (not in High paths; release-related but not `release.yml`; confirm against `.claude/loop.config.md` at implement) |
| `tests/test_release_write_schemas.py` | lines 170-172: add `F-005`, `T-012`, `A-1` to ok; remove `A-1` from bad; add `f-005`, `-005`, `F005`, `F-` to bad (keep `ABCDEFGHIJK-1`, `ADM-1234567`) | criteria 1, 2 | no |
| `tests/test_releases_write_api.py` | add one test near line 116 (`test_create_201_pending`): PUT with `ticket_id` `F-005` -> 201; `f-005` -> 422 (422 case is also covered by the parametrized list at line 447; may add `"f-005"` there instead) | API criterion | no |
| `tests/test_release_log_script.py` | add test after line 59 for `F-005.2: wardrobe filters`, `T-012: tidy`, `bump deps`; check the produced body validates with `ReleasePut` as the existing test at line 68 does | criterion 3 | no |
| `docs/spec-v1.md` | lines 257 and 532: grammar `{1,9}` -> `{0,9}` (prefix 1-10 chars); read the lines first (very long) and edit only the regex and any "2-10" wording | criterion 4 | no |
| `docs/release-log.md` | line 52: "like `ADM-123`" -> mention one-letter prefixes, e.g. "like `ADM-123` or `F-005` (prefix 1-10 capitals/digits)"; line 65 context optional | criterion 4 | no |

## Data model / migration
None. `ticket_id` lives in the `changes` JSON with no DB constraint.

## API contract
| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| PUT | `/api/v1/apps/{key}/releases/{environment}/{version}` | `changes[].ticket_id` pattern widened | unchanged | unchanged (201/200/422) | unchanged (releases-scope app credential) |

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `test_release_write_schemas.py › test_ticket_id_and_risk_formats` (edit) | ok: `F-005`, `T-012`, `A-1`, `ADM-012`, `USR-05a`, `BUG-003`, `A1-123456`; bad: `f-005`, `-005`, `F005`, `F-`, `ABCDEFGHIJK-1`, `ADM-1234567`, `ADM-1\n`, `ADM-1A` |
| `test_releases_write_api.py › test_ticket_id_one_letter_prefix_201` (new) | 201 for `F-005`; 422 for `f-005` |
| `test_release_log_script.py › test_change_item_one_letter_ticket_ids` (new) | `F-005.2: …` -> `F-005`; `T-012: tidy` -> `T-012`; `bump deps` -> no `ticket_id`; body accepted by `ReleasePut` |

## Approach
1. Edit regex in `write_schemas.py` (line 47) and `release_log.py` (line 30); keep both identical in meaning.
2. Note `TICKET_RE` uses lookarounds `(?<![A-Za-z0-9])` / `(?![A-Za-z0-9])`: `F-005.2` matches `F-005` because `.` is not alphanumeric; confirm in the new test. A title like `ADM-12` still yields `ADM-12` (leftmost match). A lone-letter match inside words is blocked by the lookbehind.
3. Update tests, then docs.
4. Run `make check`. R7: no other edits; R2/R3/R4 unaffected (no schema, route or auth change).

## Specialist input used
None (fast lane).

## Assumptions
- `A-1` was previously in the schema "bad" list; moving it to ok is the intended consequence of the amendment.
- Hotspots: `release_log.py` and `tests/test_release_log_script.py` were added 2026-12-06 on this branch; a one-line change keeps the byte-identical copies in other repos easy to resync (follow-up per repo, already listed in the ticket).
- Accepted risk per ticket: a PR title like `A-1 fix` now yields a ticket id.

## Blocking questions
None.

## Split proposal
None.
