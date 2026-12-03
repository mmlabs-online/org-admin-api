"""Identity email copy (English): plain text + email-safe HTML, landing-page style (USR-44).

Every dynamic value is escaped by the builder where it is inserted; `_Copy` fields and theme
values are trusted constants only.
"""

from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Final

_NAVY: Final = "#1A2442"
_PRIMARY: Final = "#243259"
_PRIMARY_BG: Final = "#F4F6FC"
_PRIMARY_LIGHT: Final = "#E8EBF3"
_GOLD: Final = "#F2B233"
_INK: Final = "#1A2238"
_MUTED: Final = "#5F6780"
_HEAD: Final = "'Fredoka','Arial Rounded MT Bold',Arial,sans-serif"
_BODY: Final = "'Nunito','Segoe UI',Arial,sans-serif"
_SITE_URL: Final = "https://mmlabs.online"

# One fixed inline image; never add per-recipient parts or remote images (tracking).
LOGO_CID: Final = "logo-text@mmlabs.online"
LOGO_PATH: Final = Path(__file__).parent / "assets" / "logo-text.png"

# Constant: never put app/org names or any user data in a header.
VERIFY_SUBJECT: Final = "Verify your mmlabs email"
RESET_SUBJECT: Final = "Reset your mmlabs password"
INVITE_SUBJECT: Final = "You're invited to an organization"


@dataclass(frozen=True)
class EmailContent:
    subject: str
    text: str = field(repr=False)  # holds the one-time link
    html: str = field(repr=False)  # holds the one-time link


@dataclass(frozen=True)
class _Copy:
    title: str
    paragraphs: tuple[str, ...]  # trusted HTML constants; builders escape dynamic values first
    note: str
    ignore: str


@dataclass(frozen=True)
class _Theme:
    tint: str  # pastel band behind the icon (landing: mint / sky / gold-light)
    accent: str  # strong colour of the same family
    icon: str


_MINT_THEME: Final = _Theme("#D5F3E6", "#4CC39A", "&#9993;&#65039;")
_SKY_THEME: Final = _Theme("#DCEBFF", "#5B9BF0", "&#128273;")
_GOLD_THEME: Final = _Theme("#FFF1CF", _GOLD, "&#128587;")


def _checked_link(link: str) -> str:
    if not link.startswith(("https://", "http://")) or "#token=" not in link:
        raise ValueError("email link must be an http(s) origin with a #token= fragment")
    return link


def _button(href: str, label: str) -> str:
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center">'
        f'<tr><td align="center" bgcolor="{_GOLD}" style="border-radius:28px;'
        f'border:3px solid {_NAVY};border-bottom-width:6px;">'
        f'<a href="{href}" target="_blank" rel="noopener noreferrer" '
        f'style="display:inline-block;padding:14px 34px;font-family:{_HEAD};font-size:17px;'
        f"font-weight:600;color:{_NAVY};text-decoration:none;"
        f'border-radius:28px;">{label}</a></td></tr></table>'
    )


def _copy_block(copy: _Copy) -> str:
    paras = "".join(
        f'<p style="margin:0 0 14px;font-family:{_BODY};font-size:16px;line-height:1.6;'
        f'color:{_MUTED};font-weight:500;">{p}</p>'
        for p in copy.paragraphs
    )
    return (
        f'<h1 style="margin:0 0 14px;font-family:{_HEAD};font-size:28px;line-height:1.2;'
        f'font-weight:600;color:{_NAVY};">{copy.title}</h1>{paras}'
    )


def _note(text: str, theme: _Theme) -> str:
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
        f'<tr><td style="background:{theme.tint};border-radius:16px;padding:12px 16px;'
        f"font-family:{_BODY};font-size:14px;line-height:1.5;color:{_INK};font-weight:700;"
        f'border-left:5px solid {theme.accent};">{text}</td></tr></table>'
    )


def _render(
    *, subject: str, preheader: str, link: str, button: str, theme: _Theme, copy: _Copy
) -> str:
    href = escape(link, quote=True)
    link_text = escape(link, quote=True)
    small = f"font-family:{_BODY};font-size:13px;line-height:1.6;color:{_MUTED};"
    table = 'role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><meta name="supported-color-schemes" content="light">
<title>{escape(subject)}</title>
<style>
@media (max-width:600px){{ .card{{border-radius:20px !important}} \
.pad{{padding:28px 22px !important}} }}
</style></head>
<body style="margin:0;padding:0;background:{_PRIMARY_BG};">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{escape(preheader)}</div>
<table {table} bgcolor="{_PRIMARY_BG}">
<tr><td align="center" style="padding:32px 16px;">
<table {table} style="max-width:560px;">

<tr><td align="center" style="padding:0 0 20px;">
<a href="{_SITE_URL}" target="_blank" rel="noopener noreferrer"><img src="cid:{LOGO_CID}" \
width="150" alt="mmlabs"
 style="display:block;width:150px;height:auto;border:0;font-family:{_HEAD};font-size:28px;\
color:{_NAVY};"></a>
</td></tr>

<tr><td class="card" bgcolor="#FFFFFF" style="background:#FFFFFF;border:3px solid {_NAVY};\
border-bottom-width:8px;border-radius:28px;">
<table {table}>
<tr><td align="center" bgcolor="{theme.tint}" style="background:{theme.tint};\
border-radius:25px 25px 0 0;padding:28px 0 24px;">
<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
<td align="center" valign="middle" width="72" height="72" bgcolor="#FFFFFF"
 style="width:72px;height:72px;border-radius:36px;border:3px solid {_NAVY};font-size:32px;\
line-height:72px;">{theme.icon}</td>
</tr></table></td></tr>

<tr><td class="pad" style="padding:36px 40px 12px;">
{_copy_block(copy)}
<div style="padding:10px 0 24px;">{_button(href, button)}</div>
{_note(copy.note, theme)}
<p style="margin:18px 0 0;{small}">{copy.ignore}</p>
</td></tr>

<tr><td style="padding:12px 40px;"><div style="border-top:2px dashed {_PRIMARY_LIGHT};\
font-size:0;line-height:0;">&nbsp;</div></td></tr>

<tr><td style="padding:12px 40px 32px;">
<p style="margin:0 0 6px;{small}">Button not working? Paste this link into your browser:</p>
<p style="margin:0;font-family:{_BODY};font-size:13px;line-height:1.5;word-break:break-all;">
<a href="{href}" target="_blank" rel="noopener noreferrer" \
style="color:{_PRIMARY};font-weight:700;">{link_text}</a></p>
</td></tr>
</table></td></tr>

<tr><td align="center" style="padding:28px 16px 0;">
<p style="margin:0 0 6px;font-family:{_HEAD};font-size:16px;font-weight:600;\
color:{_NAVY};">mmlabs</p>
<p style="margin:0 0 4px;{small}">Small, friendly apps for everyday work life. \
One account opens them all.</p>
<p style="margin:0;{small}"><a href="{_SITE_URL}" target="_blank" rel="noopener noreferrer" \
style="color:{_MUTED};font-weight:700;">mmlabs.online</a></p>
</td></tr>

</table></td></tr></table>
</body></html>"""


def verification_message(link: str) -> EmailContent:
    link = _checked_link(link)
    text = (
        "Hello,\n\n"
        "Open the link below to verify the email address of your mmlabs account. "
        "The link works once and expires in 24 hours.\n\n"
        f"{link}\n\n"
        "If you did not create an mmlabs account, you can ignore this email.\n\n"
        "mmlabs\n"
    )
    html = _render(
        subject=VERIFY_SUBJECT,
        preheader="Verify your email to start using mmlabs apps.",
        link=link,
        button="Verify email",
        theme=_MINT_THEME,
        copy=_Copy(
            "Verify your email",
            (
                "Hello,",
                "Click the button below to verify the email address of your mmlabs account.",
            ),
            "The link works once and expires in 24 hours.",
            "If you did not create an mmlabs account, you can ignore this email.",
        ),
    )
    return EmailContent(VERIFY_SUBJECT, text, html)


def reset_message(link: str) -> EmailContent:
    link = _checked_link(link)
    text = (
        "Hello,\n\n"
        "Open the link below to set a new password for your mmlabs account. "
        "The link works once and expires in 30 minutes. After the reset, every signed-in "
        "session of the account ends.\n\n"
        f"{link}\n\n"
        "If you did not ask to reset your password, you can ignore this email; your password "
        "is unchanged.\n\n"
        "mmlabs\n"
    )
    html = _render(
        subject=RESET_SUBJECT,
        preheader="Set a new password for your mmlabs account.",
        link=link,
        button="Set a new password",
        theme=_SKY_THEME,
        copy=_Copy(
            "Reset your password",
            ("Hello,", "Click the button below to set a new password for your mmlabs account."),
            "The link works once and expires in 30 minutes. "
            "After the reset, every signed-in session of the account ends.",
            "If you did not ask to reset your password, you can ignore this email; "
            "your password is unchanged.",
        ),
    )
    return EmailContent(RESET_SUBJECT, text, html)


def invitation_message(link: str, app_name: str, org_name: str | None) -> EmailContent:
    link = _checked_link(link)
    org_text = f' "{org_name}"' if org_name else ""
    text = (
        "Hello,\n\n"
        f"You have been invited to join an organization{org_text} on {app_name}. Sign in with "
        "this exact email address, then open the link below to accept. The link works once "
        "and will expire.\n\n"
        f"{link}\n\n"
        "If you do not know about this invitation, you can ignore this email.\n\n"
        "mmlabs\n"
    )
    app = f'<strong style="color:{_NAVY};">{escape(app_name)}</strong>'
    org = (
        f' <strong style="color:{_NAVY};">&ldquo;{escape(org_name)}&rdquo;</strong>'
        if org_name
        else ""
    )
    html = _render(
        subject=INVITE_SUBJECT,
        preheader=f"You're invited to join an organization on {app_name}.",
        link=link,
        button="Accept invitation",
        theme=_GOLD_THEME,
        copy=_Copy(
            "You're invited",
            (
                "Hello,",
                f"You have been invited to join the organization{org} on {app}. "
                "Sign in with this exact email address, then click the button below to accept.",
            ),
            "The link works once and will expire.",
            "If you do not know about this invitation, you can ignore this email.",
        ),
    )
    return EmailContent(INVITE_SUBJECT, text, html)
