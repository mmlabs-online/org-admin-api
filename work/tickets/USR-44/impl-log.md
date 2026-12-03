## Attempt 1 — 2026-12-02

Environment: no Docker; local PostgreSQL 16 via `service postgresql start`, databases `org_admin` and `org_admin_test` (user postgres / password postgres).

### Files touched
| File | Required because |
|---|---|
| `app/modules/email/messages.py` | English-only copy; `EmailContent` (subject, text, html); ported draft renderer; link check; `LOGO_CID`/`LOGO_PATH` |
| `app/modules/email/assets/logo-text.png` | Inline CID logo. 8315 bytes, SHA-256 `8fe73f9b7f68f0b896bb2af4629cf15aa162b408da9dd7a3d191a2b693f17405`, identical to `/home/user/mmlabs-online/landing/assets/logo-text.png` |
| `app/modules/email/sender.py` | `OutgoingEmail.html` (`repr=False`); `multipart/alternative` with HTML part as `multipart/related` + inline logo |
| `app/modules/auth/email_verification.py`, `app/modules/auth/password_reset.py`, `app/modules/invitations/service.py` | Callers pass `html=content.html` |
| `tests/test_email_messages.py` (new), `tests/test_email_sender.py`, `tests/test_email_dispatcher.py` | Plan tests |

### Tests added / changed
- tests/test_email_messages.py: all plan tests (subjects, no Vietnamese, plain text, link in text/html, escaping, style, no active content, link check, repr).
- tests/test_email_sender.py: `test_gmail_sender_builds_alternative_with_inline_logo`, `test_each_builder_sends_same_link_in_both_parts[3]`; extended starttls test, `test_classification`, `test_outgoing_email_repr_hides_secrets`.
- tests/test_email_dispatcher.py: `_email()` gets `html=`; the existing `test_logs_never_contain_token_link_or_address` now also asserts `<html` is not logged (instead of a new separate test).
- Deviation from plan text: the link appears 3 times in the HTML (button href, fallback href, visible text), so `test_link_in_text_and_html` asserts 3, not 2.

### Checks (actual output summary)
- ruff check app tests: All checks passed. `ruff check .` and `ruff format --check .` fail only on the kit file `.github/scripts/risk_tier.py` (13 lint errors, 1 unformatted); pre-existing and untouched, so `make lint` (and hence `make check`) exits non-zero on it.
- typecheck (`mypy app`): Success: no issues found in 220 source files
- test: 4741 passed, 2 warnings in 897.60s

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- `.github/scripts/risk_tier.py` fails ruff (kit-managed; fix in spaceM project-kit).
- Front-ends should redeem tokens only after an explicit click (scanner risk); check SPF/DKIM/DMARC; optional hosted logo URL; Vietnamese/per-user language later.

### Scope self-check
- Could the diff be smaller? No.
- Diff size: see `git show --stat`.
