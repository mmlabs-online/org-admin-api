Status: READY

# Plan — USR-44: Send identity emails as HTML in the mmlabs landing-page style

Gate: `app/modules/email/**` and `app/modules/auth/**` are High paths. Ming pre-approved this plan in chat on
2026-12-02 ("auto approve plan", relayed by the orchestrator). PR merge stays with Ming (High, never agent-merged).

## Scope summary
- `docs/spec-v1.md` §5.8 (line 92): "**Email flows:** email verification and password reset by one-time, expiring
  links, sent through Gmail SMTP behind an `EmailSender` interface; resend at most 1/min and 5/day per email (D3)."
- `docs/adr/0007-email-verification-and-delivery.md`: delivery through `EmailSender`. It says nothing about message
  format or language, so neither the spec nor the ADR conflicts with this ticket.
- Ticket scope: "each builder (`verification_message`, `reset_message`, `invitation_message`) also returns an HTML body
  that follows the approved draft … The draft is the starting point; its layout, colours and copy are approved."
  "**English only:** remove the Vietnamese copy from subjects, plain-text bodies and HTML." "`OutgoingEmail` … gets an
  HTML body field. `GmailSmtpSender` sends `multipart/alternative` … The HTML field holds the one-time link too, so it
  gets `repr=False`." "Callers … pass the HTML body through."
- Out of scope (ticket): link paths, token format, TTLs, throttling, daily cap, dispatcher; no template engine or new
  dependency; no per-app branding or dark-mode styling; no language selection.
- Ming, 2026-12-02: "design approved from the draft previews; English only for now (Vietnamese dropped temporarily)."
- `work/decisions.md` has nothing on email format or language.

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | Each of the three emails is sent as `multipart/alternative` with a `text/plain` part and a `text/html` part. Both parts carry the same link. | `tests/test_email_sender.py › test_gmail_sender_builds_alternative_with_inline_logo` (MIME tree, order, charset); `tests/test_email_messages.py › test_link_in_text_and_html[verify/reset/invite]`; `tests/test_email_sender.py › test_each_builder_sends_same_link_in_both_parts[...]` |
| 2 | Subjects and both bodies are English only (no Vietnamese left in `messages.py`). Plain text keeps the current English wording, TTL facts and the "ignore this email" line. | `tests/test_email_messages.py › test_subjects_are_english_constants`, `test_no_vietnamese_in_module_or_output`, `test_plain_text_keeps_english_copy[...]` |
| 3 | Every dynamic value in the HTML (`link`, `app_name`, `org_name`) is HTML-escaped, in `href` and visible text. | `tests/test_email_messages.py › test_invitation_html_escapes_names`, `test_link_escaped_in_href_and_text[...]`, `test_preheader_and_title_escaped` |
| 4 | HTML matches the approved draft (colours, card, icon band, gold button, fallback text, preheader, footer); no `<script>`, no external CSS, no forms. | `tests/test_email_messages.py › test_html_has_landing_style[...]`, `test_html_has_no_active_or_external_content[...]`; reviewer compares the rendered HTML against `verify-680.png`, `reset-680.png`, `invite-680.png`, `verify-375.png` (open the output of the three builders in a browser; the CID logo will show as `alt="mmlabs"` there, which is expected). |
| 5 | `OutgoingEmail` never prints the HTML body in `repr`/logs (R11). Existing delivery, classification and dispatcher tests still pass. | `tests/test_email_sender.py › test_outgoing_email_repr_hides_secrets` (extended), `test_classification` (extended), `tests/test_email_dispatcher.py` (all, with the updated `_email()`), `tests/test_email_messages.py › test_message_parts_repr_hides_bodies` |
| 6 | `make check` is green. | `make check` |

## Ming verification after merge
- Send the three emails from staging to a real Gmail inbox (web + mobile app) and, if possible, Outlook; compare with
  the screenshots. Check that the logo shows **inline** (CID) and is not also listed as a separate attachment in the
  clients used. Gmail falls back to Arial Rounded / Arial (expected, ticket).
- Confirm the logo choice (CID, see Assumptions A1). If Ming prefers the hosted URL once
  `https://mmlabs.online/assets/logo-text.png` is confirmed reachable, that is a small follow-up.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/modules/email/messages.py` | Rewrite: English-only copy; `EmailContent` result (subject, text, html); port of the draft's `render()` and helpers; link check (R-3); logo CID constant | Scope: builders return HTML; English only | **Yes** (`app/modules/email/**`) |
| `app/modules/email/assets/logo-text.png` | New: copy of `/home/user/mmlabs-online/landing/assets/logo-text.png` (521x214 PNG, ~8 KB), byte-identical | Logo embedded as CID (ticket risk note, consult R-5) | **Yes** |
| `app/modules/email/sender.py` | `OutgoingEmail.html: str = field(repr=False)`; `GmailSmtpSender.send` builds `multipart/alternative` with the HTML part as `multipart/related` + inline logo | Scope: `OutgoingEmail` HTML field, multipart sending | **Yes** |
| `app/modules/auth/email_verification.py` | `prepare()` (lines 110-113): use `EmailContent`, pass `html=` | Scope: callers pass HTML through | **Yes** (`app/modules/auth/**`) |
| `app/modules/auth/password_reset.py` | `forgot()` (lines 85-89): same | same | **Yes** |
| `app/modules/invitations/service.py` | `create()` (lines 237-244): same | same | No |
| `tests/test_email_messages.py` | New: pure unit tests for the builders | AC 2, 3, 4 | No |
| `tests/test_email_sender.py` | `_email()` (lines 86-89) gets `html=`; new MIME-tree and repr/log tests | AC 1, 5 | No |
| `tests/test_email_dispatcher.py` | `_email()` (lines 64-67) gets `html=` (constructor now requires it); add caplog assertion that no HTML/token is logged | AC 5 | No |

Nothing else. `Dockerfile` already copies `app/` wholesale (`COPY app ./app`, line 11), and `pyproject.toml` has no
build-system/package-data section (the app runs from source), so the PNG ships without packaging changes. No
`.gitattributes` exists; git detects PNG as binary on its own.

## Data model / migration
None.

## API contract
None. No endpoint, status code or response changes. Only the content of the sent email changes.

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `tests/test_email_messages.py › test_builders_return_subject_text_html[verify/reset/invite]` | Each builder returns `EmailContent` with non-empty `subject`, `text`, `html`; `html` starts with `<!doctype html>` and has `lang="en"` |
| `… › test_subjects_are_english_constants` | Subjects equal `Verify your mmlabs email`, `Reset your mmlabs password`, `You're invited to an organization` exactly |
| `… › test_subject_does_not_depend_on_names` | `invitation_message` subject is identical for different `app_name`/`org_name` (incl. `None` and hostile values) (R-6) |
| `… › test_no_vietnamese_in_module_or_output` | Reads `messages.py` source (`Path(messages.__file__).read_text("utf-8")`) and all three outputs; asserts no char in U+1EA0–U+1EF9 and none of `ăâđêôơưĂÂĐÊÔƠƯ` and no `Xin chào` |
| `… › test_plain_text_keeps_english_copy[verify/reset/invite]` | Text body keeps the current English sentences verbatim (e.g. `"The link works once and expires in 24 hours."`, `"expires in 30 minutes. After the reset, every signed-in session of the account ends."`, `"If you did not create an mmlabs account, you can ignore this email."`, the invite `"Sign in with this exact email address"` line), ends with `"mmlabs\n"`, and has no `"---"` separator |
| `… › test_link_in_text_and_html[verify/reset/invite]` | The same link appears in `text` once and in `html` as `href="<link>"` and as visible text (count of `#token=<token>` in html == 2) |
| `… › test_link_escaped_in_href_and_text[verify/reset/invite]` | Link `https://a.mmlabs.online/verify-email?x="&y#token=abc` appears as `href="https://a.mmlabs.online/verify-email?x=&quot;&amp;y#token=abc"` and the same escaped form as the anchor text; raw `x="&y` never appears in html (R-2) |
| `… › test_invitation_html_escapes_names` | `app_name = org_name = '"><script>alert(1)</script>&'`: html contains no `<script`, no `"><`-breakout from the value, and contains `&lt;script&gt;`, `&quot;` and `&amp;`; also checked with `org_name=None` (no org fragment) (AC 3) |
| `… › test_preheader_and_title_escaped` | Invite preheader with hostile `app_name` is escaped inside the hidden preheader `<div>`; `<title>` equals the escaped subject (`You&#x27;re invited…`) |
| `… › test_html_has_landing_style[verify/reset/invite]` | Contains `#F4F6FC`, `#1A2442`, `#F2B233`, `border-radius:28px`, the theme tint (`#D5F3E6` / `#DCEBFF` / `#FFF1CF` respectively), `Fredoka`, `Nunito`, `"Button not working? Paste this link into your browser:"`, the footer tagline, `src="cid:` + `LOGO_CID`, `alt="mmlabs"`, `rel="noopener noreferrer"` |
| `… › test_html_has_no_active_or_external_content[verify/reset/invite]` | Lower-cased html has no `<script`, `<form`, `<link`, `@import`, `fonts.googleapis`, `<iframe`, `javascript:`; every `src="` value starts with `cid:` (no remote images, R-5) |
| `… › test_link_must_be_http_origin_with_token` | `verification_message("javascript:alert(1)#token=x")`, `("data:text/html,x#token=x")`, `("https://a.mmlabs.online/verify-email")` (no `#token=`) each raise `ValueError`; the error message does not contain the link (R-3) |
| `… › test_message_parts_repr_hides_bodies` | `repr(EmailContent)` contains neither the token nor `<html` |
| `tests/test_email_sender.py › test_gmail_sender_builds_alternative_with_inline_logo` | Sent `EmailMessage`: root `multipart/alternative`; parts in order `text/plain` then `multipart/related`; related = `text/html` + `image/png`; png part has `Content-ID: <LOGO_CID>`, `Content-Disposition: inline`, bytes equal to the asset file; both text parts `charset="utf-8"`; token present in plain and html (R-5, R-7) |
| `… › test_each_builder_sends_same_link_in_both_parts[verify/reset/invite]` | Build each message with a sentinel token via the real builders, send through `GmailSmtpSender` (FakeSMTP), parse `get_body(("plain",))` / `get_body(("html",))`: the token is in both (AC 1) |
| `… › test_gmail_sender_starttls_with_default_context_and_login` (existing, adjusted) | `smtp.message.get_content()` no longer works on a multipart root; switch to `smtp.message.get_body(preferencelist=("plain",)).get_content()` |
| `… › test_outgoing_email_repr_hides_secrets` (existing, extended) | `repr()` and `str()` of an `OutgoingEmail` with HTML containing the sentinel token hide `to`, subject, body and html (no `<html`, no token) (R-4) |
| `… › test_classification` (existing, extended) | Also assert the sentinel token and `<html` are not in `str(exc.value)` / `repr(exc.value)` (R-4) |
| `tests/test_email_dispatcher.py › _email()` + `test_dispatcher_logs_hide_html_and_token` | Constructor update; send success and a permanent failure, `caplog.text` contains neither `TOKEN` nor `<html` (R-4) |

Existing API tests (`test_email_verification_api.py`, `test_password_reset_api.py`, `test_invitations_create.py`,
`tests/invitation_factories.py`) read `email.body` (the plain text); they must keep passing unchanged.

## Approach
1. **Asset.** Copy `/home/user/mmlabs-online/landing/assets/logo-text.png` to
   `app/modules/email/assets/logo-text.png` (binary copy, e.g. `cp`; do not re-encode).
2. **`messages.py`** (pure module, stdlib only: `dataclasses`, `html.escape`, `pathlib`):
   - Module docstring: "Identity email copy (English): plain text + email-safe HTML in the mmlabs landing-page style
     (USR-44). Every dynamic value is escaped by the builder where it is inserted; `_Copy` fields and theme values are
     trusted constants only."
   - `@dataclass(frozen=True) class EmailContent: subject: str; text: str = field(repr=False); html: str = field(repr=False)`.
     Builders keep their names and parameters and return `EmailContent` instead of `tuple[str, str]`.
   - Constants from the draft (`NAVY`, `PRIMARY`, `PRIMARY_BG`, `PRIMARY_LIGHT`, `GOLD`, `INK`, `MUTED`, `HEAD`,
     `BODY`, `SITE_URL`) as module-private `Final` constants. Drop `LOGO_URL`; add
     `LOGO_CID: Final = "logo-text@mmlabs.online"` and `LOGO_PATH: Final = Path(__file__).parent / "assets" / "logo-text.png"`
     with a comment: "One fixed inline image; never add per-recipient parts or remote images (tracking)."
   - Subjects as constants with a comment "Constant: never put app/org names or any user data in a header" (R-6).
   - Port `render()` and `_button`, `_lang_block` (rename `_copy_block`), `_note` from the draft, with these changes:
     - **Delete the `@import` line** (R-1); keep the `<style>` with only the `@media` block.
     - Logo `<img src="cid:{LOGO_CID}" width="150" alt="mmlabs" …>` (A1).
     - Every `<a>` gets `target="_blank" rel="noopener noreferrer"` (R-8).
     - Rename `Lang` → `_Copy` (no language concept any more), `paragraphs: tuple[str, ...]` (immutable, mypy-clean),
       field comment "trusted HTML constants; builders escape dynamic values before inserting them".
     - Rename `GOLDT` → `_GOLD_THEME` (and `MINT`/`SKY` → `_MINT_THEME`/`_SKY_THEME`).
     - Replace the curly quotes around the org name with `&ldquo;`/`&rdquo;` entities (ruff RUF001 flags the literal
       characters; the rendered result is identical).
     - Split long lines for ruff (100 cols); keep the triple-quoted page template, it is fine for E501 only if lines
       stay ≤100 — break the long `<tr><td …>` lines with implicit string concatenation or `\n` inside the template.
     - `render()` keeps escaping `subject` (title), `preheader` and `link` itself (`escape(link, quote=True)` for both
       `href` and visible text — `quote=True` is the default; use it for both for clarity).
   - **Link check (R-3, adapted):** `_checked_link(link: str) -> str` called first in every builder: raise
     `ValueError("email link must be an http(s) origin with a #token= fragment")` (fixed message, never the link)
     unless `link.startswith(("https://", "http://"))` and `"#token=" in link`. No environment check here: the origin
     has already passed `normalize_origin` (only `https://*.mmlabs.online` or loopback, `app/modules/rbac/origins.py`
     lines 25-54) and `allowed_origins` drops loopback in staging/production (lines 70-74). Tests and local dev use
     `http://localhost:…` origins, which this check accepts.
   - Plain text = the current English half verbatim (lines 14-19, 37-44, 62-68 of today's file), without the
     Vietnamese half and the `---` separator. Keep the verbs as they are today ("Open the link below…"); the HTML
     copy says "Click the button below…" as in the approved draft.
   - `invitation_message`: build `app = escape(app_name)` and `org = escape(org_name)` once at the top and use only
     the escaped values in the HTML paragraph; the preheader receives the raw `app_name` and `render()` escapes it
     (one escape per value, never double).
3. **`sender.py`:**
   - `OutgoingEmail`: add `html: str = field(repr=False)  # holds the one-time link` directly after `body`
     (no default, so every caller must supply it; all constructors use keywords). Docstring/comment: "Never pass
     through `dataclasses.asdict`, audit `changes` or logs: `repr=False` does not hide fields there."
   - `GmailSmtpSender.send`: `msg.set_content(email.body)`; `msg.add_alternative(email.html, subtype="html")`;
     `html_part = msg.get_body(preferencelist=("html",))` (assert not None for mypy);
     `html_part.add_related(_LOGO_PNG, maintype="image", subtype="png", cid=f"<{LOGO_CID}>")` (stdlib sets
     `Content-Disposition: inline`). Load the bytes once at import time, `_LOGO_PNG: Final = LOGO_PATH.read_bytes()`:
     no sync file I/O inside the async `send`, and a missing asset fails at startup, not at first send.
   - `DisabledEmailSender` unchanged (logs purpose and user_id only).
4. **Callers:** in `email_verification.py:110-113`, `password_reset.py:85-89`, `invitations/service.py:237-244`
   replace `subject, body = …` with `content = …` and build
   `OutgoingEmail(to=…, subject=content.subject, body=content.text, html=content.html, purpose=…, user_id=…)`.
   No other change (link format, paths, ordering of audit/logging stay).
5. **Tests** as listed. Use `tests/fakes.FakeEmailSender` unchanged.
6. `make check`; record in `impl-log.md` the byte size / SHA-256 of the copied PNG and that it matches the source.

Rules: R1 (pure message module, no HTTP/ORM; services unchanged in shape), R5/R11 (no token or HTML in `repr`, logs
or error messages; `ValueError` message fixed), R6 (no error-shape change; a `ValueError` from a bad link would be an
internal 500 via ADM-048, unreachable with validated origins), R7 (only the files above), R10 (no hosted login UI;
emails only), no new dependency (ticket).

## Specialist input used
`consult-security-architect.md`:
- **R-1 adopted:** drop the Google Fonts `@import`; font stacks with fallbacks only; `@media` block kept. Tested by
  `test_html_has_no_active_or_external_content`.
- **R-2 adopted:** builders are the only places that take dynamic values and escape them at insertion; `render()`
  escapes link, preheader and title; `_Copy` documented as trusted constants. Tests as proposed (hostile names, link
  with `"` and `&`, no `<script`/`<form`/`<link`/`@import`).
- **R-3 adopted in a reduced form:** scheme must be `http://` or `https://` and the link must contain `#token=`; raise
  `ValueError` otherwise. The env-dependent "http only for loopback outside production" part is rejected for this
  module: it would make the pure message module depend on settings, and the origin rules already guarantee it
  (`normalize_origin` allows http only for loopback; `allowed_origins` drops loopback in staging/production). Tests
  use `https://stoktok.mmlabs.online`; local dev uses `http://localhost:…`, which stays accepted. This also answers
  consult open question 3: no non-loopback `http://` origin can be registered.
- **R-4 adopted:** `html: str = field(repr=False)` after `body`, no default; `EmailContent` hides `text`/`html` too;
  `asdict` warning as a comment; repr/str/caplog/`EmailDeliveryError` tests.
- **R-5 adopted, CID chosen** (A1): `multipart/related` inside the HTML alternative, logo bytes from a committed
  file, MIME-tree test, `alt="mmlabs"` kept, no other remote images (asserted).
- **R-6 adopted:** constant subjects with a "never put names in a header" comment; subject-invariance test.
- **R-7 adopted:** parse the sent message: `text/plain` before the HTML (related) part, token in both, utf-8.
- **R-8 adopted:** `rel="noopener noreferrer"` on every link.
- Consult risk "link scanners that run JavaScript may consume tokens" and open question 2: out of scope → follow-up
  (front-ends should redeem verify/invite tokens only after an explicit click).
- Consult risk "SPF/DKIM/DMARC matter more with branded HTML": ops follow-up, not this ticket.

## Assumptions
- **A1 — Logo: CID inline image (for Ming to confirm).** The hosted URL `https://mmlabs.online/assets/logo-text.png`
  could not be verified (proxy denies the host from this environment). The ticket names CID as the fallback when the
  URL is not confirmed, and the consult leans CID (no open pings, no dependence on the landing site's paths, no
  "change every sent email" risk). Cost: ~8 KB per email (base64 ~11 KB) and a small chance that some clients also
  list the logo as an attachment (checked in Ming's manual test). Switching to the hosted URL later is a ~10-line
  change in `messages.py`/`sender.py`.
- **A2:** A fixed `Content-ID` (`<logo-text@mmlabs.online>`) for every message is acceptable; it is unique within each
  message, which is what clients resolve `cid:` against, and it carries no per-recipient data.
- **A3:** Plain text keeps today's English wording verbatim ("Open the link below…"), as the AC says; the HTML uses
  the approved draft copy ("Click the button below…"). The two differ slightly by design.
- **A4:** The draft's emoji icons (HTML numeric entities `&#9993;&#65039;`, `&#128273;`, `&#128587;`) are kept as in
  the approved screenshots.
- **A5:** `EmailContent` replaces the `tuple[str, str]` return type; there are no other importers of the builders
  (grep: only the three callers).
- **A6 — Hotspots:** the only open tickets are ADM-007 (`IN_PROGRESS`, release pipeline) and ADM-063 (`DONE`,
  Cache-Control/ETags). Neither touches the files in this plan as far as the board shows; no rebase expected.
- **A7:** Size ~450-550 changed lines, but most of it is the ported, already-approved draft HTML and tests; it fits
  one implement/review cycle, so no split.
- Follow-ups (not in this diff): (1) front-ends redeem tokens only after a user click (scanner risk); (2) check
  SPF/DKIM/DMARC alignment for the sender domain; (3) optionally switch to the hosted logo URL if Ming prefers it;
  (4) Vietnamese / per-user language, when Ming brings it back.

## Blocking questions
None.

## Split proposal
None.
