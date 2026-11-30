"""Keep query strings out of uvicorn's access log (ADM-047, R5/R11).

uvicorn logs every request on `uvicorn.access` with the 5 args
`(client_addr, method, path_with_query_string, http_version, status)`
(`protocols/http/h11_impl.py`, `httptools_impl.py`). Query strings can carry full emails or other
filter values, so the filter cuts `args[2]` at the first `?` (uvicorn percent-encodes a literal `?`
in the path, so the first one is always the delimiter).

The filter sits on the logger, so it survives uvicorn's `dictConfig` (which runs before the app is
imported, also in the `--reload` child). A later logging config that replaces or disables
`uvicorn.access` (gunicorn, `--log-config`) must be re-checked against `tests/test_access_log.py`.
"""

import logging
from collections.abc import Mapping

ACCESS_LOGGER = "uvicorn.access"


def _strip(value: str) -> str:
    return value.split("?", 1)[0]


class AccessLogQueryFilter(logging.Filter):
    """Drop the query string from the access-log record; never drops the record itself."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str):
            record.args = (*args[:2], _strip(args[2]), *args[3:])
        elif isinstance(args, tuple):
            # Unexpected shape (uvicorn upgrade): fail closed, cut every string.
            record.args = tuple(_strip(a) if isinstance(a, str) else a for a in args)
        elif isinstance(args, Mapping):
            record.args = {k: _strip(v) if isinstance(v, str) else v for k, v in args.items()}
        return True


def install_access_log_filter() -> None:
    logger = logging.getLogger(ACCESS_LOGGER)
    if any(isinstance(f, AccessLogQueryFilter) for f in logger.filters):
        return
    logger.addFilter(AccessLogQueryFilter())
