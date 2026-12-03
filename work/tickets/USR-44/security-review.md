# USR-44 — security review (appsec-engineer)

## Attempt 1

Verdict: **no 🔴 or 🟡 findings. Security PASS** for USR-44, subject to a green `make check` from the reviewer.

Scope: `git diff origin/main...HEAD` on the product code: `app/modules/email/messages.py`, `app/modules/email/sender.py`, the three callers, the new asset `app/modules/email/assets/logo-text.png`, and the tests. I checked the diff against the ticket's acceptance criteria and the security-architect consult (R-1 to R-8). I also ran `uv run pytest tests/test_email_messages.py tests/test_email_sender.py tests/test_email_dispatcher.py`: 61 passed. I did not run the full `make check`; the reviewer owns that gate.

### What I checked
- **Escaping.** The link is escaped once with `quote=True` and used for both the `href` and the visible text (`app/modules/email/messages.py:164-165`).
  - `app_name` and `org_name` are escaped where they are inserted (`messages.py:331-336`).
  - The invite preheader contains raw `app_name`, but `_render` escapes the whole preheader (`messages.py:178`), and `<title>` is escaped too (`messages.py:172`).
  - Every attribute value is double-quoted, so an attribute breakout is not possible.
  - Tests cover a hostile name `"><script>…&` and a link containing `"`/`&` (`tests/test_email_messages.py:94-117`).
- **No active or external content.** The Google Fonts `@import` is gone (consult R-1 done). There is no `<script>`, `<form>` or `<link>`, and a test enforces this (`test_email_messages.py:140-150`). The only remote references are plain links to `https://mmlabs.online`. There are no remote images, so no tracking pixel.
- **Link validation (R-3).** `_checked_link` (`messages.py:122-125`) requires an `http(s)://` prefix and `#token=`, and rejects `javascript:`, which is tested (`test_email_messages.py:159-164`). The link origin already comes from `_validated_link_origin`, a registered app origin (`app/modules/auth/deps.py:103-119`). This is defence in depth, which is what we want.
- **repr/log hiding (R11, R-4).** `OutgoingEmail.html` has `repr=False` and a comment warning against `asdict`/audit (`app/modules/email/sender.py:36-38`). `EmailContent.text/html` are `repr=False` (`messages.py:95-99`). The dispatcher logs only `purpose`/`user_id` (`app/modules/email/dispatcher.py:127-128`). Nothing in the diff calls `asdict`.
  - Tests check that `repr`/`str` and `EmailDeliveryError` contain no HTML and no token (`tests/test_email_sender.py:196-197, 201-203`).
- **MIME.** The structure is `multipart/alternative` → `text/plain` then `multipart/related` (`text/html` + `image/png`, inline, fixed `Content-ID`), all utf-8. A test asserts the full tree (`test_email_sender.py:210-226`). The same link is in both parts for all three builders (`test_email_sender.py:229-255`).
- **Headers.** Subjects and the `From` display name are constants with a "never put names in a header" comment (`messages.py:89-92`). A test confirms the subject does not change with the names (`test_email_messages.py:48`). The default `EmailMessage` policy rejects CR/LF in headers. No new header input is added.
- **CID logo.** It is one constant, repo-committed PNG, read once at import (`sender.py:28`), with no per-recipient data (comment at `messages.py:85`). The PNG's only text chunk is `Software=Figma`: no EXIF and no personal or location metadata. The Dockerfile's `COPY app ./app` ships the asset, and `.dockerignore` does not exclude it.

### Findings
- 🟢 **The link check accepts `http://` for any host, including in production** (`messages.py:123`). Consult R-3 suggested `https://`, with `http://localhost`/`127.0.0.1` allowed only outside production. It is not exploitable today, because origins come from the staff-managed `apps.origins` allow-list. If a plain-`http` production origin were ever registered, though, the one-time tokens would travel over cleartext after the click.
  - Fix (optional, hardening): either pass an `allow_insecure: bool` flag derived from settings into the builders, or reject `http://` unless the host is `localhost`/`127.0.0.1`.
  - Better, as a follow-up: enforce `https` at origin registration (consult open question 3).
- 🟢 **The check at `messages.py:122-125` is case-sensitive** (`HTTPS://` is rejected). This fails closed and needs no action. Origins are normalised lower-case by `normalize_origin`.
- 🟢 **`_Copy.title`, `note`, `ignore` and `paragraphs` are inserted unescaped** (`messages.py:140-158, 204-205`). They are safe today because every value is a constant or was escaped in advance, and the module docstring (`messages.py:57-58`) plus the hostile-name test guard this. This is a residual pattern risk for future copy edits (consult R-2); nothing needs to change now.
- 🟢 **`sender.py` reads the logo at import** (`sender.py:28`). If the asset is ever missing, the app fails at startup rather than per send. Failing loudly is the right behaviour, and the current Docker build includes the asset. No action.

### Follow-ups (out of scope)
1. Enforce `https://` on registered `apps.origins` in production. This would also let `_checked_link` become https-only.
2. On the front-end verify/reset/invite pages, ask for an explicit "Confirm" click before redeeming the token, so link scanners that run JavaScript cannot consume one-time tokens (consult risk; this exists already, the HTML change does not make it worse).
3. Ops: confirm SPF/DKIM/DMARC alignment for the sending domain. Branded HTML makes look-alike phishing more convincing.
