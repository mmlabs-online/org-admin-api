## Attempt 1 — 2026-12-06
Verdict: PASS

### Checks (run by reviewer)
- ruff check app tests migrations .github/scripts/release_log.py — All checks passed
- ruff format --check (same paths) — 464 files already formatted
- mypy app — Success, no issues in 220 source files
- pytest -q (full, local Postgres) — 4749 passed, 2 warnings (matches impl-log's fixed state)
- Not counted: pre-existing ruff/format errors in kit-managed `.github/scripts/risk_tier.py` (red on main, out of scope).

### Acceptance criteria
- [x] 1. PUT accepts F-005, T-012, still ADM-012/USR-05a/BUG-003 — test_ticket_id_and_risk_formats (ok list), test_ticket_id_one_letter_prefix_201; regex at write_schemas.py:47 is `[A-Z][A-Z0-9]{0,9}-[0-9]{1,6}[a-z]?`.
- [x] 2. 422 for f-005, -005, F005, F-, 11-char prefix, 7-digit — bad list in same schema test; API test f-005 -> 422.
- [x] 3. release_log.py extraction — TICKET_RE one-token change ({1,9} -> {0,9}); test_change_item_one_letter_ticket_ids and extended body-validation test pass.
- [x] 4. Docs — spec-v1.md lines 257 and 532 contain `{0,9}`; docs/release-log.md line 52 updated.
- [x] 5. Green checks — all green except the pre-existing risk_tier.py failure.

### Issues
None.

### Rules (CLAUDE.md)
No violations found. R7: diff touches only plan-listed files (plus ticket impl-log); no High path changed; no schema, route or auth change.

### Blockers from review agents
None

### Nits (do not block)
- The plan's schema test ok-list also named `BUG-003`/`A1-123456`; the implementation keeps `A1-123456` and `BUG-001`, equivalent coverage.

### Follow-ups (out of scope)
- Resync release_log.py copies in other repos.
- Fix ruff errors in kit-managed risk_tier.py in spaceM project-kit.
- Ming verification after merge: none.
