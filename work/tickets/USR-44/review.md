## Attempt 1 — 2026-12-02
Verdict: PASS

### Checks (run by reviewer)
Environment: local PostgreSQL 16 (`service postgresql start`), default `TEST_DATABASE_URL` (postgres/postgres, `org_admin_test`).
- `uv run ruff check .`: exit 1. All 13 errors are in `.github/scripts/risk_tier.py` (counted per file, no other file listed).
  `uv run ruff check app tests`: "All checks passed!".
- `uv run ruff format --check .`: "1 file would be reformatted, 519 files already formatted". The one file is `risk_tier.py`.
  With `--exclude .github/scripts/risk_tier.py`: "519 files already formatted".
- `.github/scripts/risk_tier.py` is byte-identical to `origin/main`: `git diff --quiet origin/main HEAD -- <file>` and the
  worktree diff are both empty. This failure is pre-existing kit-managed code and is not part of this diff.
- `uv run mypy app`: "Success: no issues found in 220 source files".
- `uv run pytest -q` (full suite): "7 failed, 4734 passed in 898.89s". All 7 failures (`test_admin_auth` hs256/typ_jwt,
  `test_admin_guards` x2, `test_app_credentials_api` x2, `test_app_credentials_migration`) are `relation "users"/"apps" does not exist`
  or `deadlock detected`. I caused them myself by starting two extra pytest runs against the same test DB while the full run
  was going. When I re-ran those 4 files on their own, with the email/verification/reset/invitation API files: "360 passed in 76.77s".
  The implementer's full-suite result (4741 passed) agrees with 4734 + 7.
- `alembic check`: not required (no `migrations/` or model change).

### Acceptance criteria
- [x] Each email is `multipart/alternative` with `text/plain` + `text/html`, and both carry the same link. Evidence:
      `tests/test_email_sender.py::test_gmail_sender_builds_alternative_with_inline_logo` (MIME tree: plain, then related(html + png)),
      `test_each_builder_sends_same_link_in_both_parts[verify|reset|invite]`, `tests/test_email_messages.py::test_link_in_text_and_html`;
      the code is in `app/modules/email/sender.py` `send()` (`add_alternative` + `add_related`). Passed.
- [x] English only, and the plain text keeps the old English wording. Evidence: `test_no_vietnamese_in_module_or_output`, `test_subjects_are_english_constants`,
      `test_plain_text_keeps_english_copy`. I compared it by hand with `git show origin/main:app/modules/email/messages.py`: each plain body
      is exactly the old English half, without the Vietnamese half and the `---`.
- [x] Dynamic values are HTML-escaped (href and visible link text). Evidence: `test_invitation_html_escapes_names` (hostile `"><script>…&`),
      `test_link_escaped_in_href_and_text`, `test_preheader_and_title_escaped`. In `messages.py`, `app_name`/`org_name` are escaped
      exactly once where they are inserted, and `_render` escapes the link, preheader and title.
- [x] The HTML matches the approved draft, with no script, external CSS or forms. Evidence: `test_html_has_landing_style`,
      `test_html_has_no_active_or_external_content`. I compared the code line by line with `design-draft.py`. The only changes are the
      planned ones: `@import` removed, CID logo, `rel="noopener noreferrer"`, `&ldquo;/&rdquo;` entities and a tuple instead of a list.
      I rendered verify (680 and 375 px) and invite (680 px) in headless Chrome and compared them with `invite-680.png`/`verify-375.png`.
      Layout, colours, icon band, button, note, fallback link and footer match. The fonts fall back from Fredoka/Nunito,
      which is expected without the `@import`.
- [x] `OutgoingEmail` hides the HTML in `repr`/logs. Evidence: `html: str = field(repr=False)` (sender.py), `test_outgoing_email_repr_hides_secrets`
      (repr + str), `test_classification` (no token/`<html` in the error), the dispatcher log tests assert `<html` is absent,
      and `test_message_parts_repr_hides_bodies`. The existing dispatcher, sender and API tests pass.
- [x] `make check` is green, except the pre-existing kit file. Lint and format on everything in this diff are clean, mypy is clean and pytest is green (see Checks).
      `make lint` still exits non-zero because of `.github/scripts/risk_tier.py`, which is unchanged from origin/main.

Ming verification after merge (copy into the PR):
- Send the three emails from staging to Gmail (web + mobile) and, if possible, Outlook. Compare them with the screenshots and check that
  the logo shows inline (CID) and is not listed as an attachment.
- Confirm the CID logo choice (plan A1), or ask for the hosted URL as a follow-up.

### Issues
None.

### Rules (CLAUDE.md)
No violations found.
- R1: `messages.py` is pure, and the callers changed only in how they build `OutgoingEmail`.
- R5/R11: no token or HTML in repr, logs or the `ValueError` message.
- R7: all changed code files are in the plan's file list. The work/ files are the ticket artifacts plus the board row for the new ticket.
- No new dependency.
- The logo asset SHA-256 `8fe73f9b…7405` matches `/home/user/mmlabs-online/landing/assets/logo-text.png`.

### Blockers from review agents
None.

### Nits (do not block)
- `test_invitation_html_escapes_names`: the `'"><script'` assertion is already covered by the `"<script" not in html` assertion above it.
- `_render` computes `href` and `link_text` with the same `escape(link, quote=True)`. One variable would do; the planned split is harmless.
- `sender.py` reads the logo at import time (`_LOGO_PNG`). This is intended (fails at startup), but a missing asset now breaks every import of
  `app.modules.email.sender`, tests included. That is acceptable because the asset is committed.

### Follow-ups (out of scope)
- `.github/scripts/risk_tier.py` fails ruff lint and format, so `make check` is red on main. Fix it in spaceM project-kit.
- From the plan: front-ends redeem tokens only after an explicit click (link-scanner risk); check SPF/DKIM/DMARC alignment;
  optional hosted logo URL; Vietnamese or per-user language later.
