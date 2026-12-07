# ADM-064: Accept one-letter ticket ids (F-005, T-012) in release changes

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P3 |
| Size | XS |
| Areas | api |
| Gate | none |
| Depends on | — |
| Needs Ming | — (spec change approved in chat, 2026-12-06; see Notes) |
| Attempts | 0 |
| Created | 2026-12-06 |
| Claimed by | — |
| PR | — |

## Goal
TuDoCuaTui's ticket ids (`F-005`, `F-005.2`, `T-012`) have a one-letter prefix, so the release log
records its PRs without a ticket id. Accept a one-letter prefix so every app's release lists its tickets.

## Scope reference
- `docs/spec-v1.md` §5.13 "Field formats and limits (OQ45)": `ticket_id` grammar
  `^[A-Z][A-Z0-9]{1,9}-[0-9]{1,6}[a-z]?$`. **This ticket amends that grammar** (Ming, 2026-12-06).
- `docs/release-log.md` (ADM-037) and `.github/scripts/release_log.py` (solo 2026-12-06).

## Scope
- New grammar: `^[A-Z][A-Z0-9]{0,9}-[0-9]{1,6}[a-z]?$` (prefix 1–10 chars), on the release write
  (`app/modules/releases/write_schemas.py`).
- Same grammar in `.github/scripts/release_log.py` (`TICKET_RE`), so the CI script extracts `F-005` from
  a PR title (and `F-005` from `F-005.2: …`).
- Spec §5.13 OQ45 text and `docs/release-log.md` updated to the new grammar.

## Out of scope
- Copying the updated script to simap, TuDoCuaTui, ricotdin and admin-pan (one small PR per repo after
  this merges; listed as a follow-up).
- Any other field rule; stored releases (no migration: the column has no DB check).

## Acceptance criteria
- [ ] `PUT /api/v1/apps/{key}/releases/{environment}/{version}` accepts `changes[].ticket_id` `F-005`
      and `T-012` (201/200) and still accepts `ADM-012`, `USR-05a`, `BUG-003`.
- [ ] It still answers 422 for `f-005`, `-005`, `F005`, `F-`, an 11-character prefix and a 7-digit number.
- [ ] `release_log.py` sets `ticket_id` `F-005` for the title `F-005.2: wardrobe filters` and `T-012`
      for `T-012: tidy`, and still none for `bump deps`; its body passes `ReleasePut`.
- [ ] `docs/spec-v1.md` (§5.13 OQ45) and `docs/release-log.md` show the new grammar.
- [ ] `make check` green.

## Technical notes
- Files: `app/modules/releases/write_schemas.py` (`_TICKET_ID`), `.github/scripts/release_log.py`,
  `tests/test_release_write_schemas.py`, `tests/test_releases_write_api.py`,
  `tests/test_release_log_script.py`, `docs/spec-v1.md`, `docs/release-log.md`.
- No High path, no migration: `ticket_id` is stored inside the `changes` JSON without a DB constraint.
- Risk: a single capital letter followed by `-<digits>` in a PR title (e.g. `A-1 fix`) is now read as a
  ticket id; acceptable (public PR title text, staff view only).

## Test plan
- Unit: schema cases above (`test_release_write_schemas.py`); script cases (`test_release_log_script.py`).
- API: one write with `F-005` → 201, `f-005` → 422 (`test_releases_write_api.py`).

## Notes / answers from Ming
- Plan approved (2026-12-06, batch 2026-12-06-1): Ming said "chạy luôn" (run it now) for the batch; Gate `none`, no blocking questions.
- 2026-12-06 (chat): Ming agreed to create this ticket after the release-log rollout showed TuDoCuaTui
  PRs without ticket ids; it changes the OQ45 grammar.

## Handoff
- 2026-12-06 (claude, batch 2026-12-06-1): plan (planner, sonnet) → implement attempt 1 (implementer, 1888be4) → review PASS (reviewer, sonnet; full pytest 4749 passed) + security review PASS (appsec-engineer, no 🔴/🟡). Agent calls: 4 (planner, implementer, reviewer, appsec). Real tier: medium (with ADM-065, `.github/` path). Shared PR with ADM-065 from `claude/cool-curie-lxye91`; Ming merges. `make check` red only on the pre-existing kit-managed `.github/scripts/risk_tier.py` ruff errors (also red on main). Follow-ups: copy `release_log.py` to simap, TuDoCuaTui, ricotdin, admin-pan; fix `risk_tier.py` in spaceM project-kit.
