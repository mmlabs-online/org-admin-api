import pytest

from app.modules.rbac.admin_url import (
    AdminUrlError,
    check_admin_url,
    origin_of,
    parse_admin_url,
)

A = "https://a.mmlabs.online"


def _reason(value: str) -> str:
    with pytest.raises(AdminUrlError) as info:
        parse_admin_url(value)
    return info.value.reason


def test_parse_normalizes_scheme_host_and_default_port() -> None:
    url = parse_admin_url("HTTPS://A.MMLABS.ONLINE:443/Path#/Frag")
    assert url.value == "https://a.mmlabs.online/Path#/Frag"
    assert url.origin == A


def test_parse_bare_origin() -> None:
    assert parse_admin_url(A).value == A


@pytest.mark.parametrize("value", [f"{A}/admin?tab=1", f"{A}/?", f"{A}?x=1", f"{A}/a?b#c"])
def test_parse_query_refused(value: str) -> None:
    assert _reason(value) == "admin_url_invalid"


def test_parse_question_mark_in_fragment_allowed() -> None:
    value = f"{A}/#/admin?tab=1"
    assert parse_admin_url(value).value == value


def test_parse_length() -> None:
    ok = f"{A}/" + "a" * (2048 - len(A) - 1)
    assert len(ok) == 2048 and parse_admin_url(ok).value == ok
    assert _reason(ok + "a") == "admin_url_too_long"
    assert _reason("\x00" * 3000) == "admin_url_too_long"


@pytest.mark.parametrize(
    "value",
    [
        "",
        f" {A}/",
        f"{A}/\tx",
        f"{A}/\rx",
        f"{A}/\nx",
        f"{A}/\u00e9",
        "https://b\u00fccher.mmlabs.online/",
        "http://a.mmlabs.online/",
        "javascript:alert(1)",
        "data:text/html,x",
        "ftp://a.mmlabs.online/",
        "https:a.mmlabs.online",
        "https:/a.mmlabs.online",
        "https:///evil.example",
        "//a.mmlabs.online/",
        "https://a.mmlabs.online\\@evil.example/",
        "https://a.mmlabs.online@evil.example",
        "https://u:p@a.mmlabs.online/",
        "https://a.mmlabs%2eonline/",
        "https://a.mmlabs.online./",
        "https://evil.example/",
        "https://api.mmlabs.online/",
        "https://a.mmlabs.online:8443/",
        "https://127.1/",
        "https://0x7f.0.0.1/",
        f"{A}/%zz",
        f"{A}/<x>",
        f'{A}/"',
        f"{A}/{{x}}",
    ],
)
def test_parse_invalid(value: str) -> None:
    assert _reason(value) == "admin_url_invalid"


def test_parse_fragment_after_host_is_safe() -> None:
    assert parse_admin_url(f"{A}#@evil.example").origin == A


def test_parse_loopback_variants() -> None:
    assert parse_admin_url("http://localhost:3000/admin").origin == "http://localhost:3000"
    assert parse_admin_url("https://localhost/").value == "https://localhost/"
    assert parse_admin_url("http://127.0.0.1:8080").origin == "http://127.0.0.1:8080"
    url = parse_admin_url("http://[::1]:5173/#/admin")
    assert (url.origin, url.value) == ("http://[::1]:5173", "http://[::1]:5173/#/admin")
    assert parse_admin_url("http://localhost:80/x").value == "http://localhost/x"


@pytest.mark.parametrize("env", ["staging", "production"])
def test_check_loopback_refused_in_staging_and_production(env: str) -> None:
    url = parse_admin_url("http://localhost:3000/admin")
    with pytest.raises(AdminUrlError) as info:
        check_admin_url(url, ["http://localhost:3000"], env)
    assert info.value.reason == "admin_url_loopback_not_allowed"


@pytest.mark.parametrize("env", ["local", "test"])
def test_check_loopback_allowed_in_local_and_test(env: str) -> None:
    check_admin_url(parse_admin_url("http://localhost:3000/a"), ["http://localhost:3000"], env)
    with pytest.raises(AdminUrlError) as info:
        check_admin_url(parse_admin_url("http://localhost:3001/a"), ["http://localhost:3000"], env)
    assert info.value.reason == "admin_url_host_not_in_origins"


def test_check_origin_not_in_origins() -> None:
    with pytest.raises(AdminUrlError) as info:
        check_admin_url(parse_admin_url("https://b.mmlabs.online/"), [A], "test")
    assert info.value.reason == "admin_url_host_not_in_origins"
    check_admin_url(parse_admin_url(f"{A}/x"), [A], "production")


def test_error_never_echoes_value() -> None:
    with pytest.raises(AdminUrlError) as info:
        parse_admin_url("https://secret-token.example/")
    assert str(info.value) == "admin_url_invalid"


def test_origin_of() -> None:
    assert origin_of(f"{A}/x#z") == A
    assert origin_of("http://[::1]:5173/#/a") == "http://[::1]:5173"
