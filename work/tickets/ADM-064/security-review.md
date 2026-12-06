# Security review — ADM-064

## Attempt 1 (appsec-engineer, diff 6824393..1888be4)

**Verdict: PASS (security).** No 🔴 or 🟡.

- 🟢 `app/modules/releases/write_schemas.py:47` — `_TICKET_ID` still `fullmatch` on a strict, `extra="forbid"` model; bounded quantifiers, no nested repetition (no ReDoS; 100k input ≈1 µs); max 18 chars; full-width/non-ASCII digits, `F-005.2`, `F-005ab`, trailing newline still rejected. Auth class, rate limit, body cap unchanged; `ticket_id` never reaches audit/logs.
- 🟢 `.github/scripts/release_log.py:30` — `TICKET_RE` output only goes into the JSON body and is revalidated server-side; no shell/format use. Grammars stay identical (checked by `test_change_item_one_letter_ticket_ids` via `ReleasePut`). `A-1`-style matches in titles are an accepted correctness trade-off (ticket Technical notes).
- 🟢 No storage/migration exposure (`ticket_id` lives in `changes` JSON).
- 💭 `docs/spec-v1.md:257` example list could also name `F-005` (optional).

Follow-ups (out of scope): keep `TICKET_RE` identical to `_TICKET_ID` when copying `release_log.py` to the app repos; any UI linking `ticket_id` should build the URL from a fixed template.
