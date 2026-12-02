"""Draft: HTML email layout in the mmlabs landing-page style (preview only, not in the repo yet).

Email-safe: tables, inline styles, no web-font dependency (Fredoka/Nunito with fallbacks),
bulletproof button, every dynamic value HTML-escaped.
"""

from dataclasses import dataclass
from html import escape

NAVY = "#1A2442"
PRIMARY = "#243259"
PRIMARY_BG = "#F4F6FC"
PRIMARY_LIGHT = "#E8EBF3"
GOLD = "#F2B233"
INK = "#1A2238"
MUTED = "#5F6780"
HEAD = "'Fredoka','Arial Rounded MT Bold',Arial,sans-serif"
BODY = "'Nunito','Segoe UI',Arial,sans-serif"
LOGO_URL = "https://mmlabs.online/assets/logo-text.png"
SITE_URL = "https://mmlabs.online"


@dataclass(frozen=True)
class Lang:
    title: str
    paragraphs: list[str]  # already escaped HTML
    note: str
    ignore: str


@dataclass(frozen=True)
class Theme:
    tint: str  # pastel band behind the icon (landing: mint / sky / gold-light)
    accent: str  # strong colour of the same family
    icon: str


def _button(href: str, label: str) -> str:
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center">'
        f'<tr><td align="center" bgcolor="{GOLD}" style="border-radius:28px;border:3px solid {NAVY};'
        f'border-bottom-width:6px;">'
        f'<a href="{href}" target="_blank" style="display:inline-block;padding:14px 34px;'
        f"font-family:{HEAD};font-size:17px;font-weight:600;color:{NAVY};text-decoration:none;"
        f'border-radius:28px;">{label}</a></td></tr></table>'
    )


def _lang_block(lang: Lang, *, big: bool) -> str:
    size = "28px" if big else "22px"
    paras = "".join(
        f'<p style="margin:0 0 14px;font-family:{BODY};font-size:16px;line-height:1.6;'
        f'color:{MUTED};font-weight:500;">{p}</p>'
        for p in lang.paragraphs
    )
    return (
        f'<h1 style="margin:0 0 14px;font-family:{HEAD};font-size:{size};line-height:1.2;'
        f'font-weight:600;color:{NAVY};">{lang.title}</h1>{paras}'
    )


def _note(text: str, theme: Theme) -> str:
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
        f'<tr><td style="background:{theme.tint};border-radius:16px;padding:12px 16px;'
        f"font-family:{BODY};font-size:14px;line-height:1.5;color:{INK};font-weight:700;"
        f'border-left:5px solid {theme.accent};">{text}</td></tr></table>'
    )


def render(
    *, subject: str, preheader: str, link: str, button: str, theme: Theme, lang: Lang
) -> str:
    href = escape(link, quote=True)
    link_text = escape(link)
    small = f"font-family:{BODY};font-size:13px;line-height:1.6;color:{MUTED};"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><meta name="supported-color-schemes" content="light">
<title>{escape(subject)}</title>
<style>
@import url('https://fonts.googleapis.com/css2?family=Fredoka:wght@600&family=Nunito:wght@500;700&display=swap');
@media (max-width:600px){{ .card{{border-radius:20px !important}} .pad{{padding:28px 22px !important}} }}
</style></head>
<body style="margin:0;padding:0;background:{PRIMARY_BG};">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{escape(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{PRIMARY_BG}">
<tr><td align="center" style="padding:32px 16px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:560px;">

<tr><td align="center" style="padding:0 0 20px;">
<a href="{SITE_URL}" target="_blank"><img src="{LOGO_URL}" width="150" alt="mmlabs"
 style="display:block;width:150px;height:auto;border:0;font-family:{HEAD};font-size:28px;color:{NAVY};"></a>
</td></tr>

<tr><td class="card" bgcolor="#FFFFFF" style="background:#FFFFFF;border:3px solid {NAVY};border-bottom-width:8px;border-radius:28px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
<tr><td align="center" bgcolor="{theme.tint}" style="background:{theme.tint};border-radius:25px 25px 0 0;padding:28px 0 24px;">
<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
<td align="center" valign="middle" width="72" height="72" bgcolor="#FFFFFF"
 style="width:72px;height:72px;border-radius:36px;border:3px solid {NAVY};font-size:32px;line-height:72px;">{theme.icon}</td>
</tr></table></td></tr>

<tr><td class="pad" style="padding:36px 40px 12px;">
{_lang_block(lang, big=True)}
<div style="padding:10px 0 24px;">{_button(href, button)}</div>
{_note(lang.note, theme)}
<p style="margin:18px 0 0;{small}">{lang.ignore}</p>
</td></tr>

<tr><td style="padding:12px 40px;"><div style="border-top:2px dashed {PRIMARY_LIGHT};font-size:0;line-height:0;">&nbsp;</div></td></tr>

<tr><td style="padding:12px 40px 32px;">
<p style="margin:0 0 6px;{small}">Button not working? Paste this link into your browser:</p>
<p style="margin:0;font-family:{BODY};font-size:13px;line-height:1.5;word-break:break-all;">
<a href="{href}" target="_blank" style="color:{PRIMARY};font-weight:700;">{link_text}</a></p>
</td></tr>
</table></td></tr>

<tr><td align="center" style="padding:28px 16px 0;">
<p style="margin:0 0 6px;font-family:{HEAD};font-size:16px;font-weight:600;color:{NAVY};">mmlabs</p>
<p style="margin:0 0 4px;{small}">Small, friendly apps for everyday work life. One account opens them all.</p>
<p style="margin:0;{small}"><a href="{SITE_URL}" target="_blank" style="color:{MUTED};font-weight:700;">mmlabs.online</a></p>
</td></tr>

</table></td></tr></table>
</body></html>"""


MINT = Theme("#D5F3E6", "#4CC39A", "&#9993;&#65039;")
SKY = Theme("#DCEBFF", "#5B9BF0", "&#128273;")
GOLDT = Theme("#FFF1CF", GOLD, "&#128587;")

VERIFY_SUBJECT = "Verify your mmlabs email"
RESET_SUBJECT = "Reset your mmlabs password"
INVITE_SUBJECT = "You're invited to an organization"


def verification_html(link: str) -> str:
    return render(
        subject=VERIFY_SUBJECT,
        preheader="Verify your email to start using mmlabs apps.",
        link=link,
        button="Verify email",
        theme=MINT,
        lang=Lang(
            "Verify your email",
            ["Hello,", "Click the button below to verify the email address of your mmlabs account."],
            "The link works once and expires in 24 hours.",
            "If you did not create an mmlabs account, you can ignore this email.",
        ),
    )


def reset_html(link: str) -> str:
    return render(
        subject=RESET_SUBJECT,
        preheader="Set a new password for your mmlabs account.",
        link=link,
        button="Set a new password",
        theme=SKY,
        lang=Lang(
            "Reset your password",
            ["Hello,", "Click the button below to set a new password for your mmlabs account."],
            "The link works once and expires in 30 minutes. After the reset, every signed-in session of the account ends.",
            "If you did not ask to reset your password, you can ignore this email; your password is unchanged.",
        ),
    )


def invitation_html(link: str, app_name: str, org_name: str | None) -> str:
    app = f"<strong style=\"color:{NAVY};\">{escape(app_name)}</strong>"
    org = f" <strong style=\"color:{NAVY};\">“{escape(org_name)}”</strong>" if org_name else ""
    return render(
        subject=INVITE_SUBJECT,
        preheader=f"You're invited to join an organization on {app_name}.",
        link=link,
        button="Accept invitation",
        theme=GOLDT,
        lang=Lang(
            "You're invited",
            [
                "Hello,",
                f"You have been invited to join the organization{org} on {app}. Sign in with this exact email address, then click the button below to accept.",
            ],
            "The link works once and will expire.",
            "If you do not know about this invitation, you can ignore this email.",
        ),
    )
