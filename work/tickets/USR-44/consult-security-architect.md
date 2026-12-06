# USR-44 — consult: security-architect (2026-12-02)

## USR-44 security consult: multipart HTML+text identity emails

The plan is sound. There is **one change that has to happen**: remove the Google Fonts `@import` from the draft. Everything else hardens the design or locks it in with tests. I found no Critical or High issues.

Files read: `ticket.md`, `design-draft.py`, `app/modules/email/sender.py`, `app/modules/email/messages.py`, `app/modules/invitations/service.py` (lines 215–255), `app/modules/invitations/rules.py`, `app/modules/auth/deps.py` (`get_link_origin`).

### Findings

1. **Escaping of `link`, `app_name` and `org_name` is correct in the draft.** `render()` escapes the link with `html.escape(link, quote=True)` for the `href` and with `escape(link)` for the visible text. `invitation_html` escapes `app_name` and `org_name`. The preheader and `<title>` are escaped too. Because every attribute is double-quoted, `quote=True` is enough to stop an attribute breakout.
   - Weak spot: `Lang.paragraphs` is documented as "already escaped HTML", and `title`, `note` and `ignore` go into the page raw. That is safe today only because those strings are constants. It is easy for a later edit to drop a dynamic value into one of them unescaped. (Medium as a pattern risk, not exploitable now.)
2. **The `<style>@import url('https://fonts.googleapis.com/...')` line in the draft is a third-party fetch every time the email is opened.** Clients that honour it (Apple Mail, iOS, some Outlook versions) send the reader's IP address, user agent and open time to Google. It is also an external stylesheet in practice, which goes against the "no external CSS file" acceptance criterion. And the ticket already says Gmail ignores web fonts. (Medium, privacy.)
3. **Remote logo (`https://mmlabs.online/assets/logo-text.png`).**
   - Privacy: one fixed URL, no query string, our own domain. That gives us at most anonymous open pings in our own server logs, and Gmail and Apple Mail Privacy Protection fetch it through a proxy anyway. Acceptable as long as nobody adds a per-recipient identifier.
   - Token leakage: none.
     - The image request is sent by the mail client and carries no `Referer` that contains the link.
     - When the user clicks, browsers never put the URL fragment in `Referer` or in the HTTP request, so `#token=` never reaches the app server or any third-party resource the landing page loads.
     - Clicking the logo goes to the site root with no token.
4. **One-time link in the HTML.** The token now appears twice in the HTML part (`href` and visible text) and twice overall with the text part. That changes nothing in exposure: it is the same message to the same mailbox.
   - Link scanners (Outlook Safe Links, Defender detonation) may open the link. Since the token is in the fragment, a plain HTTP prefetch cannot use it. A scanner that runs JavaScript could consume a verify or invite link if the front-end redeems the token automatically on page load. This risk exists today and the HTML change does not make it worse.
   - Scheme: `link_origin` comes from `_validated_link_origin`, an origin registered for the app, so no `javascript:` link can come from user input. `html.escape` does not check schemes, though.
5. **`repr` and logging.** Today `OutgoingEmail` hides `to`, `subject` and `body` from `repr`, and the dispatcher and `DisabledEmailSender` log only `purpose` and `user_id`. `classify_smtp_error` raises outside the `except` block, so no SMTP text is chained into the error. The new HTML field must follow the same pattern. I found no error tracker that captures stack-frame local variables (no Sentry), so `msg` and `email` do not leak that way.
6. **Header injection.** Subjects are constants and do not include `org_name` or `app_name`. The `From` display name is constant. `To` comes from a validated, normalised email address. `EmailMessage` uses the default policy, which rejects CR/LF in headers. The body parts are not headers, so `add_alternative(html, subtype="html")` adds no new header risk. The stdlib picks UTF-8 with quoted-printable or base64 encoding, so long HTML lines and the token survive the 998-character line limit.
7. **Untrusted names.** `safe_org_name` already rejects control and bidi characters, URLs, `@` and domain-like text, but it allows `<`, `"` and `&`. That is why HTML escaping is the boundary that matters. `app_name` is set by staff and goes through no `safe_*` filter, so it is escaped and nothing more; mail clients may still auto-link domain-like text in it (Low).

### Recommendations

- **R-1 (must, acceptance criteria: matches draft / no external CSS; privacy):** delete the `@import` line. Keep only the font stacks (`'Fredoka','Arial Rounded MT Bold',Arial,…`). The `@media` block can stay.
- **R-2 (AC: every dynamic value escaped):** escape in one place only. Make the builders the only functions that take dynamic values, and have them call `escape()` at the point where each value is inserted. Make `render()` escape the link itself; it already does. Treat everything passed in through `Lang` as trusted constants and document that. Do not interpolate unescaped `app_name` or `org_name` anywhere else, including `preheader` (fine today because `render` escapes it, so keep it that way). Tests for this criterion:
  - `org_name='"><script>alert(1)</script>&'` and an `app_name` with the same content: the HTML part contains no `<script` and no raw `">`, and does contain `&lt;script&gt;` and `&quot;`.
  - A link containing `"` and `&`: it appears as `href="…&quot;…&amp;…"` and with the same escaping in the visible text.
  - Assert there is no `<script`, `<form`, `<link` or `@import` anywhere in all three bodies.
- **R-3 (defence in depth, R11):** in `render()`, or where the link is built, assert the link starts with `https://`, or with `http://localhost` / `http://127.0.0.1` outside production, and contains `#token=`. Raise an internal error otherwise. This blocks a `javascript:` or `data:` scheme if a bad origin is ever registered.
- **R-4 (AC: no HTML body in repr/logs; R11):** add `html: str = field(repr=False)` to `OutgoingEmail`. It must come before `purpose` and `user_id` if it has no default; if it gets a default, it must go last. Note that dataclass fields with `repr=False` still appear in `dataclasses.asdict()`, so `OutgoingEmail` must never go through `asdict` or audit `changes`.
  - Test: build each message with a known token, then check that `repr(email)`, `str(email)` and the dispatcher log records (via `caplog`) contain neither the token nor any HTML. Extend the existing sender test so that a raised `EmailDeliveryError` contains neither.
- **R-5 (logo choice):** either option is acceptable. Prefer the hosted URL only if it is confirmed reachable over HTTPS. It must be a single constant URL with no query string and no per-user parts; say so in a code comment so nobody adds tracking later.
  - If you choose CID: use `multipart/related` inside the HTML alternative (`msg.get_payload()[1].add_related(png, 'image', 'png', cid=…)`), read the bytes from a file committed to the repo, and add a test for the MIME tree (`alternative` → `text/plain` + `related` → `text/html` + `image/png`).
  - In both cases keep `alt="mmlabs"`. No other remote images.
- **R-6:** keep subjects constant. Add a comment saying names must never go into a header. Also add a test that the subject does not change with `org_name` or `app_name`.
- **R-7 (AC: same link in both parts):** add a test that parses the sent `EmailMessage` and checks: the parts are `text/plain` and `text/html` in that order (plain first, so clients prefer HTML); the token appears in both parts; the charset is utf-8.
- **R-8 (minor):** `target="_blank"` is harmless in email. You may add `rel="noopener noreferrer"` for clients that render in a browser tab; it costs nothing.

### Risks

- **Link scanners that run JavaScript may consume verify or invite tokens.** This exists today, it is outside USR-44's scope, and it should go on the follow-ups list: front-ends should ask for an explicit click ("Confirm") before they POST the token, instead of redeeming it automatically on page load.
- **Remote logo:** if `mmlabs.online` is ever lost or compromised, whoever controls it can change the image shown in every email ever sent (Low; CID removes this).
- **Escaping-discipline regression** when the copy is edited later (see R-2). The tests are the guard.
- **HTML phishing look-alikes:** branded HTML makes look-alike phishing more convincing. SPF, DKIM and DMARC alignment on the sending domain matter more now. That is deliverability and ops work, not this ticket.

### Open questions

1. Logo: hosted URL or CID? Has anyone confirmed the URL is reachable over HTTPS? This needs an owner decision; leaning CID if the URL is not confirmed.
2. Do the front-end verify, reset and invite pages redeem the token automatically on load, or only after a user click? This decides how serious the scanner risk is (follow-up only).
3. Is any app origin registered in production with `http://`? If so, R-3's `https`-only check needs an allow-list for development only.
