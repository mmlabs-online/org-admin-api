"""An app's `admin_url`: link to the app's own admin UI (ADM-068, spec §5.18).

Pure functions, no settings or DB. `parse_admin_url` checks the shape and returns the stored
(normalized) form; `check_admin_url` checks the app's origins and the environment. Errors carry a
stable reason only: they never echo the submitted value.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.modules.rbac.origins import allowed_origins, is_loopback_origin, normalize_origin

MAX_ADMIN_URL_LENGTH = 2048

INVALID = "admin_url_invalid"
TOO_LONG = "admin_url_too_long"
HOST_NOT_IN_ORIGINS = "admin_url_host_not_in_origins"
LOOPBACK_NOT_ALLOWED = "admin_url_loopback_not_allowed"

_URL_RE = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*)://([^/?#]*)(.*)", re.DOTALL)
_REST_CHARS_RE = re.compile(r"[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]*")
_BAD_ESCAPE_RE = re.compile(r"%(?![0-9A-Fa-f]{2})")
_ORIGIN_PREFIX_RE = re.compile(r"[a-z]+://[^/?#]*")


class AdminUrlError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class AdminUrl:
    value: str  # normalized, as stored
    origin: str  # `scheme://host[:port]`


def parse_admin_url(value: str) -> AdminUrl:
    if len(value) > MAX_ADMIN_URL_LENGTH:
        raise AdminUrlError(TOO_LONG)
    if not value or not all("!" <= c <= "~" for c in value) or "\\" in value:
        raise AdminUrlError(INVALID)
    match = _URL_RE.fullmatch(value)
    if match is None:
        raise AdminUrlError(INVALID)
    scheme, authority, rest = match.groups()
    if scheme.lower() not in {"http", "https"} or not authority:
        raise AdminUrlError(INVALID)
    if "@" in authority or "%" in authority:
        raise AdminUrlError(INVALID)
    try:
        origin = normalize_origin(f"{scheme}://{authority}")
    except ValueError:
        raise AdminUrlError(INVALID) from None
    if origin.startswith("http://") and not is_loopback_origin(origin):
        raise AdminUrlError(INVALID)
    if _REST_CHARS_RE.fullmatch(rest) is None or _BAD_ESCAPE_RE.search(rest):
        raise AdminUrlError(INVALID)
    if "?" in rest.split("#", 1)[0]:  # a `?` inside the fragment is part of the fragment
        raise AdminUrlError(INVALID)
    return AdminUrl(value=origin + rest, origin=origin)


def check_admin_url(url: AdminUrl, origins: Iterable[str], app_env: str) -> None:
    if is_loopback_origin(url.origin) and app_env in {"staging", "production"}:
        raise AdminUrlError(LOOPBACK_NOT_ALLOWED)
    if url.origin not in allowed_origins(origins, app_env):
        raise AdminUrlError(HOST_NOT_IN_ORIGINS)


def origin_of(stored: str) -> str:
    """`stored` is a normalized `admin_url`."""
    match = _ORIGIN_PREFIX_RE.match(stored)
    return match.group(0) if match else stored
