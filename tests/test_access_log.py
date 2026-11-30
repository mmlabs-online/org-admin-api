"""The access log never carries the query string (ADM-047, R5/R11)."""

import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from uvicorn.logging import AccessFormatter
from uvicorn.protocols.utils import get_path_with_query_string

from app.core.access_log import ACCESS_LOGGER, AccessLogQueryFilter, install_access_log_filter
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
FMT = '%s - "%s %s HTTP/%s" %d'
CLIENT = "203.0.113.7:5000"


@pytest.fixture
def access_logger(monkeypatch: pytest.MonkeyPatch) -> Iterator[logging.Logger]:
    logger = logging.getLogger(ACCESS_LOGGER)
    # The migrations' `fileConfig` (session fixture) disables loggers that already exist.
    monkeypatch.setattr(logger, "disabled", False)
    before = list(logger.filters)
    yield logger
    logger.filters[:] = before


def _path(path: str, query: str) -> str:
    return get_path_with_query_string({"path": path, "query_string": query.encode()})  # type: ignore[arg-type]


def _log(logger: logging.Logger, path: str) -> None:
    logger.info(FMT, CLIENT, "GET", path, "1.1", 200)


@pytest.mark.parametrize(
    ("path", "query", "secrets"),
    [
        ("/api/v1/users", "email=a@b.c", ["email=", "a@b.c"]),
        ("/healthz", "x=1", ["x=1"]),
        ("/api/v1/apps/foo/roles", "q=a%40b.c", ["q=", "a%40b.c"]),
        ("/does-not-exist", "token=s3cr3t", ["token=", "s3cr3t"]),
        ("/", "a=1?b=2", ["a=1", "b=2"]),
    ],
)
def test_access_line_drops_query_string(
    access_logger: logging.Logger,
    caplog: pytest.LogCaptureFixture,
    path: str,
    query: str,
    secrets: list[str],
) -> None:
    create_app()
    with caplog.at_level(logging.INFO, logger=ACCESS_LOGGER):
        _log(access_logger, _path(path, query))
    records = [r for r in caplog.records if r.name == ACCESS_LOGGER]
    assert len(records) == 1
    msg = records[0].getMessage()
    assert "?" not in msg
    for secret in secrets:
        assert secret not in msg
    for expected in (CLIENT, f"GET {path} HTTP/1.1", "200"):
        assert expected in msg


def test_access_formatter_output_has_no_query(access_logger: logging.Logger) -> None:
    # Guards the 5-tuple shape against a uvicorn upgrade.
    out: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            out.append(self.format(record))

    handler = Capture()
    handler.setFormatter(
        AccessFormatter(
            fmt='%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False
        )
    )
    install_access_log_filter()
    access_logger.addHandler(handler)
    old_level = access_logger.level
    access_logger.setLevel(logging.INFO)
    try:
        _log(access_logger, _path("/api/v1/users", "email=a@b.c"))
    finally:
        access_logger.removeHandler(handler)
        access_logger.setLevel(old_level)
    assert out == [f'{CLIENT} - "GET /api/v1/users HTTP/1.1" 200 OK']


def test_install_twice_adds_one_filter(access_logger: logging.Logger) -> None:
    install_access_log_filter()
    install_access_log_filter()
    create_app()
    assert sum(isinstance(f, AccessLogQueryFilter) for f in access_logger.filters) == 1


def test_access_line_without_query_unchanged() -> None:
    args = (CLIENT, "GET", "/api/v1/users", "1.1", 200)
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, FMT, args, None)
    before = record.getMessage()
    assert AccessLogQueryFilter().filter(record) is True
    assert record.args == args
    assert record.getMessage() == before


@pytest.mark.parametrize(
    "args",
    [
        ("GET", "/x?email=a@b.c", 200),
        (CLIENT, "GET", "/x?e=1", "1.1", 200, "extra?q"),
        (CLIENT, "GE?T", 5, "1.1", 200),
        {"path": "/x?e=1", "status": 200},
        (),
        None,
    ],
)
def test_odd_args_fall_back_to_cut_every_str(args: Any) -> None:
    if isinstance(args, tuple):
        fmt = " ".join(["%s"] * len(args)) or "plain"
    elif isinstance(args, dict):
        fmt = "%(path)s %(status)s"
    else:
        fmt = "plain"
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, fmt, None, None)
    record.args = args
    assert AccessLogQueryFilter().filter(record) is True
    values = (
        record.args.values()
        if isinstance(record.args, dict)
        else (record.args or ())
        if isinstance(record.args, tuple)
        else ()
    )
    originals = list(args.values()) if isinstance(args, dict) else list(args or ())
    for new, old in zip(values, originals, strict=True):
        if isinstance(old, str):
            assert "?" not in new
        else:
            assert new == old
    record.getMessage()  # must not raise


def test_filter_only_on_uvicorn_access(access_logger: logging.Logger) -> None:
    create_app()
    for name in ("", "app.main", "uvicorn.error", "uvicorn"):
        assert not any(isinstance(f, AccessLogQueryFilter) for f in logging.getLogger(name).filters)


def test_launch_commands_disable_websockets() -> None:
    cmd = [ln for ln in (ROOT / "Dockerfile").read_text().splitlines() if ln.startswith("CMD ")]
    assert len(cmd) == 1
    parts = json.loads(cmd[0][len("CMD ") :])
    assert parts[parts.index("--ws") + 1] == "none"
    dev = next(ln for ln in (ROOT / "Makefile").read_text().splitlines() if "uvicorn" in ln)
    assert "--ws none" in dev
    compose = next(
        ln for ln in (ROOT / "docker-compose.yml").read_text().splitlines() if "uvicorn" in ln
    )
    assert "--ws none" in compose
