# Security review — ADM-047 (Attempt 1, appsec-engineer, 2026-11-30)

Saved by the orchestrator (the appsec agent is read-only at REVIEW; code read only, checked against installed uvicorn 0.54.0 — the reviewer ran the suite).

**Verdict: PASS** — no 🔴, no 🟡.

Scope: commit a963859 (diff `c5d59f1..a963859`).

## Findings (all 🟢)
- **Every uvicorn access line covered** (`app/core/access_log.py:24-36`): h11, httptools, zttp, zttp_h2 all log the 5-tuple `(client_addr, method, get_path_with_query_string(scope), http_version, status)` (`h11_impl.py:477`, `httptools_impl.py:482`, `zttp_impl.py:464`, `zttp_h2_impl.py:477`); shape kept for `AccessFormatter`; filter on the logger, so every handler gets stripped args.
- **No bypass via encoded `?` or odd request lines:** path split at the first raw `?` then unquoted; `get_path_with_query_string` (`uvicorn/protocols/utils.py:58-62`) re-quotes the path, so `%3F` stays `%3F` and the first literal `?` is the query delimiter; absolute-form targets and `?` inside the query handled; malformed request lines logged only as fixed "Invalid HTTP request received." without `exc_info` (`h11_impl.py:182-185`, `httptools_impl.py:175-178`), no access line.
- **Fails closed** (`access_log.py:31-35`): non-5-tuple args → every string cut at `?`; mapping args handled; never drops a record. Gap: `args=None` with the URL pre-formatted into `msg` — uvicorn doesn't do this; `test_access_formatter_output_has_no_query` would catch a change.
- **Installed in time, not reset:** `uvicorn.Config.__init__` runs `dictConfig` before import (also in the `--reload` child); `app/main.py:139` calls `create_app()` at import; `dictConfig` doesn't clear existing logger filters; only `migrations/env.py:13` calls `fileConfig` (separate process).
- **Other loggers:** no `request.url` / `query_params` / `query_string` passed to a logger in `app/`; `app/core/errors.py` handlers don't log; "Exception in ASGI application" (uvicorn.error, `h11_impl.py:415-416`) is fixed text + traceback (no URL); `app.*` security logs (e.g. `deployer_credential_denied`, `deployer_credentials/service.py:34`) untouched (`test_filter_only_on_uvicorn_access`).
- **`--ws none`** (`Dockerfile:18`, `Makefile:7`, `docker-compose.yml:20`) closes the WebSocket line leak (3-arg format with path+query, `websockets_impl.py:281/298/308`, also sansio/wsproto; the fallback would strip those anyway); `Upgrade: websocket` served as plain HTTP with a filtered access line; side effect: two WARNING lines on uvicorn.error per such request (no request data); no WebSocket routes.
- **Docs** (`docs/deploy.md:345-353`) accurate.

## Follow-ups (out of scope)
1. 500 tracebacks can contain parameter values (asyncpg `DataError` / `InvalidTextRepresentation` message with the bound value) via uvicorn.error — pre-existing; addressed by ADM-048 (catch-all middleware logging no exception message) or strict input validation.
2. Paths logged as-is: a percent-encoded `?` (`/api/v1/users%3Femail=…`) → 404 with the email in the path — client misuse; a test/registry check that path params are UUIDs, keys or versions would enforce it.
3. Ming: confirm the `mmlabs-online/deployment` compose file has no `command:` overriding the image CMD; else add `--ws none` there (filter works either way).
4. If `--log-config` or gunicorn is adopted, re-run `tests/test_access_log.py` against it.
