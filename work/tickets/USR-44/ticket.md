# USR-44: Send identity emails as HTML in the mmlabs landing-page style

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P2 |
| Size | M |
| Areas | security |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-02 |
| Claimed by | — |
| PR | https://github.com/mmlabs-online/org-admin-api/pull/121 |

## Goal
Email verification, password reset and organization invitation emails look like the rest of mmlabs
(the landing page at `mmlabs-online/landing`). They are sent as HTML with a plain-text fallback, in English only for now.

## Scope reference
- `docs/spec-v1.md` §5.8 **Email flows**: one-time, expiring links sent through Gmail SMTP behind an `EmailSender` interface (D3).
- `docs/adr/0007-email-verification-and-delivery.md` (delivery, `EmailSender`). This ticket changes only the message format and copy.
  Link format, TTLs, throttling and dispatch stay the same.
- Invitation email: USR-06 (`app/modules/invitations/service.py`).

## Scope
- `app/modules/email/messages.py`: each builder (`verification_message`, `reset_message`, `invitation_message`) also
  returns an HTML body that follows the approved draft (`design-draft.py`, screenshots `*-680.png`, `verify-375.png` in this folder).
  The draft is the starting point; its layout, colours and copy are approved.
  - Style from the landing page: page background `#F4F6FC`, white card with a 3 px navy `#1A2442` border (thicker at the bottom),
    radius 28 px; pastel header band with an icon (verify = mint `#D5F3E6`, reset = sky `#DCEBFF`, invite = gold-light `#FFF1CF`);
    Fredoka headings and Nunito body, with fallback fonts; gold `#F2B233` pill button with a navy border; logo on top and footer.
  - Email-safe HTML: table layout, inline styles, a bulletproof button, the link also shown as text under
    "Button not working? Paste this link into your browser:", and a hidden preheader.
- **English only:** remove the Vietnamese copy from subjects, plain-text bodies and HTML. Subjects become
  `Verify your mmlabs email`, `Reset your mmlabs password`, `You're invited to an organization`.
- `OutgoingEmail` (`app/modules/email/sender.py`) gets an HTML body field. `GmailSmtpSender` sends `multipart/alternative`:
  `set_content(text)` + `add_alternative(html, subtype="html")`. The HTML field holds the one-time link too, so it gets `repr=False`.
- Callers (`auth/email_verification.py`, `auth/password_reset.py`, `invitations/service.py`) pass the HTML body through.

## Out of scope
- Vietnamese or per-user language selection (dropped for now, may come back later).
- A template engine or new dependency (Jinja etc.), per-app branding, dark-mode-specific styling.
- Changing link paths, token format, TTLs, throttling, daily cap or the dispatcher.

## Acceptance criteria
- [ ] Each of the three emails is sent as `multipart/alternative` with a `text/plain` part and a `text/html` part. Both parts carry the same link.
- [ ] Subjects and both bodies are English only (no Vietnamese text left in `messages.py`). The plain text keeps the current
      English wording, TTL facts and the "ignore this email" line.
- [ ] Every dynamic value in the HTML (`link`, `app_name`, `org_name`) is HTML-escaped. A test with an `org_name` / `app_name`
      containing `<script>` and `"` shows only escaped text in the HTML part. The link is escaped in both the `href` and the visible text.
- [ ] The HTML matches the approved draft: landing-page colours, card, icon band, gold button, fallback link text, preheader, footer.
      It has no `<script>`, no external CSS file and no forms.
- [ ] `OutgoingEmail` never prints the HTML body in `repr`/logs (R11). Existing delivery, classification and dispatcher tests still pass.
- [ ] `make check` is green.

## Technical notes
- Files: `app/modules/email/messages.py`, `app/modules/email/sender.py`, `app/modules/auth/email_verification.py`,
  `app/modules/auth/password_reset.py`, `app/modules/invitations/service.py`, tests under `tests/` for messages and sender.
- Draft: `work/tickets/USR-44/design-draft.py` (scratch code). Port it into `messages.py` cleaned up for ruff and mypy strict.
  Use stdlib `html.escape` only.
- High path: `app/modules/email/**` → plan approval.
- Risks / open questions:
  - **Logo:** the draft loads `https://mmlabs.online/assets/logo-text.png`. This URL has not been checked to be reachable
    from the internet; the dev container cannot reach the host. If it is not reachable, embed the logo inline (CID,
    `multipart/related`) and copy the image from `mmlabs-online/landing/assets/logo-text.png`. The plan picks one; the `alt="mmlabs"` text covers blocked images.
  - Gmail ignores web fonts, so Fredoka/Nunito fall back to Arial Rounded / Arial there. This is expected.
  - `app_name` and `org_name` are untrusted text (docs/consumers.md item 15). Escaping is mandatory.

## Test plan
- Unit: each builder returns subject + text + HTML. The HTML contains the escaped link (href and text) and the escaped
  `app_name`/`org_name`, and has no unescaped `<script>`. No Vietnamese strings remain. The sender builds a
  `multipart/alternative` message with both parts. `repr(OutgoingEmail)` hides `to`/`subject`/`body`/HTML.
- Manual: send the three emails to a real Gmail inbox (and, if possible, Outlook) from staging and compare them with the screenshots.

## Notes / answers from Ming
- 2026-12-02: design approved from the draft previews; English only for now (Vietnamese dropped temporarily).
- Plan approved (2026-12-02): Ming pre-approved the plan in chat ("auto approve plan") when starting `/run USR-44`.

## Handoff

### 2026-12-02 — claude — DONE
- Agent calls: 5, about 290k subagent tokens (security-architect×1 opus 41k; planner×1 opus 69k; implementer×1 sonnet 61k; reviewer×1 opus 70k; appsec-engineer×1 opus 48k).
- Done: consult, plan (Ming pre-approved it in chat), implementation attempt 1, review PASS, security review PASS (only 🟢 notes). PR https://github.com/mmlabs-online/org-admin-api/pull/121.
- In progress / next: Ming confirms the CID logo (plan A1), reviews and merges, then does the manual staging check in Gmail/Outlook.
- Gotchas:
  - `make check` is red on main because of `.github/scripts/risk_tier.py` lint (kit-managed, unchanged here).
  - Session branch `claude/sleepy-dirac-boc0gv` was used instead of `ticket/USR-44`, and the board row changed on this branch because this session cannot push to main.
  - Local Postgres 16 without Docker.
  - Do not run two pytest processes at once on `org_admin_test`.
