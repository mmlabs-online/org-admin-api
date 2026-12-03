"""Pure unit tests for the identity email builders (USR-44)."""

import re
from collections.abc import Callable
from html import escape
from pathlib import Path

import pytest

from app.modules.email import messages
from app.modules.email.messages import (
    LOGO_CID,
    EmailContent,
    invitation_message,
    reset_message,
    verification_message,
)

TOKEN = "TokenSentinel0123456789"
LINK = f"https://stoktok.mmlabs.online/verify-email#token={TOKEN}"
HOSTILE = '"><script>alert(1)</script>&'

Builder = Callable[[str], EmailContent]
BUILDERS: dict[str, Builder] = {
    "verify": verification_message,
    "reset": reset_message,
    "invite": lambda link: invitation_message(link, "Stoktok", "Acme"),
}
TINTS = {"verify": "#D5F3E6", "reset": "#DCEBFF", "invite": "#FFF1CF"}
builders = pytest.mark.parametrize("kind", list(BUILDERS))


@builders
def test_builders_return_subject_text_html(kind: str) -> None:
    c = BUILDERS[kind](LINK)
    assert c.subject
    assert c.text
    assert c.html.startswith("<!doctype html>")
    assert 'lang="en"' in c.html


def test_subjects_are_english_constants() -> None:
    assert verification_message(LINK).subject == "Verify your mmlabs email"
    assert reset_message(LINK).subject == "Reset your mmlabs password"
    assert invitation_message(LINK, "A", "B").subject == "You're invited to an organization"


def test_subject_does_not_depend_on_names() -> None:
    subjects = {
        invitation_message(LINK, a, o).subject
        for a, o in [("Stoktok", "Acme"), ("x", None), (HOSTILE, HOSTILE)]
    }
    assert len(subjects) == 1


def test_no_vietnamese_in_module_or_output() -> None:
    texts = [Path(messages.__file__).read_text("utf-8")]
    for b in BUILDERS.values():
        c = b(LINK)
        texts += [c.subject, c.text, c.html]
    for t in texts:
        assert not re.search("[Ạ-ỹăâđêôơưĂÂĐÊÔƠƯ]", t)
        assert "Xin chào" not in t


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("verify", "The link works once and expires in 24 hours."),
        (
            "reset",
            "expires in 30 minutes. After the reset, every signed-in session of the account ends.",
        ),
        ("invite", "Sign in with this exact email address"),
    ],
)
def test_plain_text_keeps_english_copy(kind: str, expected: str) -> None:
    text = BUILDERS[kind](LINK).text
    assert expected in text.replace("\n", " ")
    assert "ignore this email" in text
    assert text.endswith("mmlabs\n")
    assert "---" not in text


@builders
def test_link_in_text_and_html(kind: str) -> None:
    c = BUILDERS[kind](LINK)
    assert c.text.count(LINK) == 1
    assert f'href="{LINK}"' in c.html
    assert c.html.count(f"#token={TOKEN}") == 3  # button href, fallback href, visible text


@builders
def test_link_escaped_in_href_and_text(kind: str) -> None:
    link = 'https://a.mmlabs.online/verify-email?x="&y#token=abc'
    escaped = "https://a.mmlabs.online/verify-email?x=&quot;&amp;y#token=abc"
    html = BUILDERS[kind](link).html
    assert f'href="{escaped}"' in html
    assert f">{escaped}</a>" in html
    assert 'x="&y' not in html


def test_invitation_html_escapes_names() -> None:
    html = invitation_message(LINK, HOSTILE, HOSTILE).html
    assert "<script" not in html
    assert '"><script' not in html
    for frag in ("&lt;script&gt;", "&quot;", "&amp;"):
        assert frag in html
    no_org = invitation_message(LINK, "Stoktok", None).html
    assert "&ldquo;" not in no_org


def test_preheader_and_title_escaped() -> None:
    html = invitation_message(LINK, HOSTILE, "Acme").html
    assert escape(f"You're invited to join an organization on {HOSTILE}") in html
    assert "<title>You&#x27;re invited to an organization</title>" in html


@builders
def test_html_has_landing_style(kind: str) -> None:
    html = BUILDERS[kind](LINK).html
    for needle in (
        "#F4F6FC",
        "#1A2442",
        "#F2B233",
        "border-radius:28px",
        TINTS[kind],
        "Fredoka",
        "Nunito",
        "Button not working? Paste this link into your browser:",
        "Small, friendly apps for everyday work life. One account opens them all.",
        f'src="cid:{LOGO_CID}"',
        'alt="mmlabs"',
        'rel="noopener noreferrer"',
    ):
        assert needle in html


@builders
def test_html_has_no_active_or_external_content(kind: str) -> None:
    html = BUILDERS[kind](LINK).html
    low = html.lower()
    for bad in (
        "<script",
        "<form",
        "<link",
        "@import",
        "fonts.googleapis",
        "<iframe",
        "javascript:",
    ):
        assert bad not in low
    assert all(v.startswith("cid:") for v in re.findall(r'src="([^"]*)"', html))


@pytest.mark.parametrize(
    "link",
    [
        "javascript:alert(1)#token=x",
        "data:text/html,x#token=x",
        "https://a.mmlabs.online/verify-email",
    ],
)
def test_link_must_be_http_origin_with_token(link: str) -> None:
    with pytest.raises(ValueError, match="email link must be") as exc:
        verification_message(link)
    assert link not in str(exc.value)


def test_message_parts_repr_hides_bodies() -> None:
    text = repr(verification_message(LINK))
    assert TOKEN not in text
    assert "<html" not in text
