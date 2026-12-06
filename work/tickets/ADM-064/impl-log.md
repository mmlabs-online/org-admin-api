
## Attempt 1 — 2026-12-06

Environment: local Postgres on localhost:5432 (trust auth; org_admin, org_admin_test), no Docker.

### Files touched
| File | Required because |
|---|---|
| app/modules/releases/write_schemas.py | `_TICKET_ID` `{1,9}` -> `{0,9}` |
| .github/scripts/release_log.py | `TICKET_RE` `{1,9}` -> `{0,9}` (one line) |
| tests/test_release_write_schemas.py | ok/bad lists for the new grammar |
| tests/test_releases_write_api.py | `test_ticket_id_one_letter_prefix_201` |
| tests/test_release_log_script.py | `test_change_item_one_letter_ticket_ids` |
| docs/spec-v1.md | OQ45 grammar (lines 257, 532) |
| docs/release-log.md | line 52 wording |

### Tests added / changed
- test_release_write_schemas.py › test_ticket_id_and_risk_formats (edited)
- test_releases_write_api.py › test_ticket_id_one_letter_prefix_201 (new)
- test_release_log_script.py › test_change_item_one_letter_ticket_ids (new)

### Checks (actual output summary)
- ruff check on changed files (app, tests, release_log.py): All checks passed
- mypy app: Success, no issues in 220 source files
- ruff format: changed files formatted; only `.github/scripts/risk_tier.py` is flagged
- pytest -q (full): 4748 passed, 1 failed (my new script test had a duplicate pr_url; fixed); the 3 touched test files re-run: 122 passed
- `make check` as a whole is red from the PRE-EXISTING ruff errors (13) and format diff in kit-managed `.github/scripts/risk_tier.py`, not touched (out of scope).

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- Fix ruff errors in kit-managed `.github/scripts/risk_tier.py` in spaceM project-kit.
- Resync `release_log.py` copies in other repos.

### Scope self-check
- Could the diff be smaller? No.
- Diff size: about +52 / -7 lines excluding impl-log.
