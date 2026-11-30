Status: READY

> READY on the defaults in `## Blocking questions for Ming` (Q1-Q3). The ticket is **High** (`app/core/**`,
> `Dockerfile`, `docker-compose.yml`), so it stops at PLAN for Ming's approval and is never merged by an agent.
> Batch 2026-11-29-1. **Hotspot:** ADM-048 (same batch, catch-all exception handler in `app/core/`) also edits
> `app/main.py` `create_app()`. This diff adds exactly one import line and one call line in `create_app()` and touches
> nothing else in that file, so the two tickets stay independent (a trivial rebase at most).

# Plan — ADM-047: Strip query strings from the access log

## Scope summary
Ticket `work/tickets/ADM-047/ticket.md`:
- Goal (line 18): "Keep full emails and other filter values out of our own access log: the uvicorn access log line
  records the method, path and status, never the query string."
- Scope (lines 25-26): "The container's access log drops the query string for every route (`GET /api/v1/users?email=…`
  logs as `GET /api/v1/users`)." / "The rest of the access line (client IP, method, path, status, duration if logged
  today) stays as it is."
- Out of scope (lines 29-31): Cloudflare / cloudflared / proxy logs; request-body logging; changing GET `email`.
- Technical notes (line 43): "uvicorn's default access logger formats from `scope["query_string"]`; a filter must not
  break `make dev` (`--reload`)."
- Ming (line 50): `/run-batch ADM-047 ADM-048 --auto-merge` taken as v1 scope confirmed (no spec section covers
  logging; the ticket's scope line 22 flags this, not a conflict).

`CLAUDE.md` R5: "No secrets, tokens or passwords in code, logs or error details." R11: "never log passwords, tokens or
full emails in errors." R7 (stay inside the plan), R8 (green `make check`). `work/decisions.md`: nothing on logging.

Verified facts in the installed uvicorn (`.venv/lib/python3.12/site-packages/uvicorn/`, constraint
`uvicorn[standard]>=0.30`):
- `protocols/http/h11_impl.py:476-484` and `protocols/http/httptools_impl.py:481-486` log on
  `logging.getLogger("uvicorn.access")` (`h11_impl.py:56`) with msg `'%s - "%s %s HTTP/%s" %d'` and 5 args
  `(client_addr, method, get_path_with_query_string(scope), http_version, status)`.
- `protocols/utils.py:58-62`: `get_path_with_query_string` = `urllib.parse.quote(scope["path"])` + `"?" + query`.
  `quote` encodes a literal `?` in the path as `%3F`, so the **first** `?` in `args[2]` is always the query delimiter.
- `logging.py:97-114`: `AccessFormatter.formatMessage` unpacks exactly those 5 args — a filter must keep the 5-tuple.
- `h11_impl.py:57` / `httptools_impl.py:61`: `access_log = access_logger.hasHandlers()` — a logger filter does not
  change that.
- Second leak: `protocols/websockets/websockets_impl.py:297-311` logs `'%s - "WebSocket %s" 403'` with
  `get_path_with_query_string` on `uvicorn.error`. With `--ws none` (`config.py:60` `"none": None`),
  `h11_impl.py:152-170` never upgrades: the request is served as plain HTTP (no WebSocket routes exist), so it goes
  through the filtered access log; the only extra line is the path-free warning `"Unsupported upgrade request."`.

## Acceptance criteria → verification
All new tests are in `tests/test_access_log.py`.

| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | A request with a query string (e.g. `GET /api/v1/users?email=a@b.c`) produces an access-log line without `?` or the email. | (a) `test_access_line_drops_query_string` and (b) `test_access_formatter_output_has_no_query`: no `?`, no `a@b.c`, no `email=` in `record.getMessage()` / formatted output. Local run (optional, recorded in impl-log): `make dev`, `curl 'http://127.0.0.1:8000/healthz?email=a@b.c'` → terminal shows `"GET /healthz HTTP/1.1" 200`. |
| 2 | The path, method and status still appear in the access-log line. | (a) and (b) assert `GET`, `/api/v1/users`, `HTTP/1.1` and `200` (and client addr `203.0.113.7:5000`) in the line; (d) `test_access_line_without_query_unchanged`: args tuple identical before/after. |
| 3 | The change applies to every route, not only `/api/v1/users`. | (a) is parametrized over `/api/v1/users?email=a@b.c`, `/healthz?x=1`, `/api/v1/apps/foo/roles?q=a%40b.c`, `/does-not-exist?token=s3cr3t` (404), `/?a=1?b=2` (cut at the first `?`). Diff: the filter is path-agnostic and attached to the logger, not to a router. (f) `test_launch_commands_disable_websockets` covers the WebSocket path for every launch command in the repo. |
| 4 | Application loggers and the request-id behaviour are unchanged. | `test_filter_only_on_uvicorn_access`: after `create_app()`, `app.main`, `uvicorn.error` and root logger carry no `AccessLogQueryFilter`; (e) shows the filter never returns `False`. Existing `tests/test_request_id.py` and all `caplog` tests green unchanged (`make check`). Diff: `app/core/request_id.py` untouched. |
| 5 | `docs/deploy.md` says what the access log contains. | Diff of `docs/deploy.md` "Operations" section: new "Access log (ADM-047)" paragraph (fields, query never logged, `--ws none`, Cloudflare still sees full URLs). |
| — | Idempotent install (consult rec. 1). | (c) `test_install_twice_adds_one_filter` (also covers `create_app()` called many times by tests). |
| — | Fail-closed fallback (consult rec. 2). | (e) `test_odd_args_fall_back_to_cut_every_str` (parametrized). |

## Ming verification after merge
- After the next release deploy: `docker compose -p org-admin-api logs --since 1h org-admin-api | grep -c '?'` on the
  Mac shows no access lines with a query string; one manual `curl 'https://api.mmlabs.online/healthz?probe=1'` appears
  as `"GET /healthz HTTP/1.1" 200`.
- Check that the deployment repo (`mmlabs-online/deployment`) compose file for `org-admin-api` has **no `command:`
  override** of the image CMD; if it has one, add `--ws none` there too (the filter itself applies regardless of the
  command, `--ws none` does not).

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/core/access_log.py` | **New.** `AccessLogQueryFilter(logging.Filter)` + `install_access_log_filter() -> None` + module constant `ACCESS_LOGGER = "uvicorn.access"`. | AC 1-3 (consult rec. 1-2). | **Yes** (`app/core/**`) |
| `app/main.py` | One import `from app.core.access_log import install_access_log_filter` and one call `install_access_log_filter()` as the first statement of `create_app()` after `settings = ...` (line 53). Nothing else. | Install the filter in every launch path that imports the app (CLI, `--reload` child, tests). Hotspot with ADM-048. | No |
| `Dockerfile` | Line 18 CMD: add `"--ws", "none"` (after `"--no-proxy-headers"`). | Close the WebSocket `uvicorn.error` leak in production (consult rec. 3, Q1). | **Yes** |
| `Makefile` | Line 7 `dev`: `uv run uvicorn app.main:app --reload --ws none`. | Same leak in local dev; keeps dev = prod behaviour. | No |
| `docker-compose.yml` | Line 20 `api.command`: append `--ws none` to the uvicorn part. | Third launch path in this repo (profile `full`); test (f) covers it. Not in the consult — added because it also launches uvicorn. | **Yes** |
| `docs/deploy.md` | New paragraph "Access log (ADM-047)" after the Operations code block (after line 343). | AC 5. | No |
| `tests/test_access_log.py` | **New.** Tests (a)-(f) + AC 4 test below. | R8, AC 1-4. | No |

No other file changes. `app/core/request_id.py`, `app/core/errors.py` (ADM-048) and `migrations/env.py` are not touched.

## Data model / migration
None.

## API contract
None (no endpoint change; response bodies, headers and status codes unchanged).

## Tests to write
File `tests/test_access_log.py`, sync tests (no DB fixture needed). Helper: a fixture `access_logger` that gets
`logging.getLogger("uvicorn.access")`, `monkeypatch.setattr(logger, "disabled", False)` (Alembic `fileConfig` in the
test session disables existing loggers — `migrations/env.py:13`; same pattern as `tests/test_admin_auth.py:282-283`),
and calls `install_access_log_filter()` (or `create_app(...)` where stated). Log calls use uvicorn's exact message
`'%s - "%s %s HTTP/%s" %d'` and args `("203.0.113.7:5000", "GET", <path>, "1.1", 200)`; build `<path>` from a fake
scope via `uvicorn.protocols.utils.get_path_with_query_string({"path": ..., "query_string": b"..."})` so the test tracks
uvicorn's own path builder.

| Test (file › name) | Covers |
|---|---|
| `test_access_log.py › test_access_line_drops_query_string[...]` (a) — after `create_app()` (test settings as other tests build them), under `caplog.at_level(logging.INFO, logger="uvicorn.access")`, log the line; parametrized over the 5 paths of AC 3. Assert exactly one record; `getMessage()` has no `?`, no query text (`email=`, `a@b.c`, `a%40b.c`, `s3cr3t`, `b=2`), and contains `203.0.113.7:5000`, `GET <path-without-query>`, `HTTP/1.1`, `200`. | AC 1, 2, 3; installation through `create_app()` |
| `test_access_log.py › test_access_formatter_output_has_no_query` (b) — attach a `logging.Handler` subclass using `uvicorn.logging.AccessFormatter(fmt='%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False)` to the logger (removed in `finally`), log the `/api/v1/users?email=a@b.c` line, assert formatted output == `203.0.113.7:5000 - "GET /api/v1/users HTTP/1.1" 200 OK`. Comment: guards the 5-tuple shape against a uvicorn upgrade. | AC 1, 2; tuple-shape regression (consult risk 2) |
| `test_access_log.py › test_install_twice_adds_one_filter` (c) — call `install_access_log_filter()` twice and `create_app()` once; exactly one `AccessLogQueryFilter` in `logger.filters`. | Idempotence |
| `test_access_log.py › test_access_line_without_query_unchanged` (d) — record for `/api/v1/users`: `record.args` equal to the original tuple, message identical. | AC 2 |
| `test_access_log.py › test_odd_args_fall_back_to_cut_every_str[...]` (e) — call `AccessLogQueryFilter().filter(record)` directly on `logging.LogRecord`s with args: 3-tuple `("GET", "/x?email=a@b.c", 200)`, 6-tuple, 5-tuple with non-str `args[2]` and a str `args[1]` containing `?`, a dict `{"path": "/x?e=1"}`, and `()` / `None`. Assert return value is `True` every time, no str arg/value contains `?`, non-str args unchanged, `getMessage()` does not raise. | Fail-closed fallback, never drops the line, AC 4 (never `False`) |
| `test_access_log.py › test_filter_only_on_uvicorn_access` — after `create_app()`, no `AccessLogQueryFilter` on `logging.getLogger()`, `"app.main"`, `"uvicorn.error"`, `"uvicorn"`. | AC 4 |
| `test_access_log.py › test_launch_commands_disable_websockets` (f) — repo root via `Path(__file__).resolve().parents[1]`: parse the `CMD [...]` JSON array of `Dockerfile` and assert `"--ws"` is followed by `"none"`; assert the `dev:` recipe line of `Makefile` and the `api.command` uvicorn part of `docker-compose.yml` (plain text search of the `command:` line is enough, no YAML dependency) contain `--ws none`. | WebSocket leak closed in every launch path in the repo (Q1) |

## Approach
1. **`app/core/access_log.py`** (module docstring: why — R5/R11, ADM-047; that uvicorn logs the 5-tuple from
   `h11_impl.py`/`httptools_impl.py`; that the filter lives on the logger, so it survives uvicorn's `dictConfig` in
   `Config.__init__`, which runs before the app import, also in the `--reload` child; that a later logging config that
   replaces or disables `uvicorn.access` — gunicorn, `--log-config`, `uvicorn.run(app_obj)` after import — must be
   re-checked against test (b)).
   - `_strip(value: str) -> str`: `value.split("?", 1)[0]` (`partition` is fine too).
   - `class AccessLogQueryFilter(logging.Filter)`, `def filter(self, record: logging.LogRecord) -> bool:`
     - if `isinstance(record.args, tuple) and len(record.args) == 5 and isinstance(record.args[2], str)`:
       `record.args = (*record.args[:2], _strip(record.args[2]), *record.args[3:])` — only `args[2]` changes.
     - elif `isinstance(record.args, tuple)`: replace every `str` element with `_strip(element)`, others unchanged.
     - elif `isinstance(record.args, Mapping)`: same per value (new `dict`).
     - always `return True` (never drop a line: uvicorn's own 500s and disconnect lines stay).
     - Do not touch `record.msg` (uvicorn's format string has no `?`; rewriting free text would corrupt it).
     - mypy `--strict`: `record.args` is `tuple[object, ...] | Mapping[str, object] | None`; build new tuples/dicts,
       no `type: ignore` needed.
   - `def install_access_log_filter() -> None`: `logger = logging.getLogger(ACCESS_LOGGER)`; return if
     `any(isinstance(f, AccessLogQueryFilter) for f in logger.filters)`; else `logger.addFilter(AccessLogQueryFilter())`.
     No handler, level, `propagate` or `disabled` change (AC 4: line content and routing unchanged).
2. **`app/main.py`**: import + first call in `create_app()` (line 53, after `settings = ...`). Called on every
   `create_app()`, idempotent. Do not move or reorder anything else (ADM-048 hotspot).
3. **Launch commands**: `Dockerfile:18` add `"--ws", "none"`; `Makefile:7` add `--ws none`; `docker-compose.yml:20`
   add `--ws none` to the uvicorn command. Line format and every other flag unchanged (`--no-proxy-headers` stays;
   client IP remains the cloudflared peer as today, consult rec. 5).
4. **`docs/deploy.md`** after the Operations block (line 343), a short paragraph:
   - Access log line (uvicorn `uvicorn.access`, stdout): `<peer ip:port> - "<METHOD> <path> HTTP/<ver>" <status>`;
     peer = cloudflared (`--no-proxy-headers`), no request id, no duration, no body.
   - The query string is never logged (`app/core/access_log.py`, ADM-047); path parameters are UUIDs, app keys and
     versions only — an endpoint must never take an email or secret as a path segment.
   - WebSockets are off (`--ws none`, no WebSocket routes); an upgrade request is answered as plain HTTP and logged
     as an access line plus `Unsupported upgrade request.`.
   - Cloudflare / cloudflared still see and may log full URLs with query strings (outside this repo); clients must not
     put secrets in query strings (admin-pan uses `POST /api/v1/users/search`, USR-28).
5. `make check` green. Rules: R5/R11 met by the filter; R7 — the root-handler finding is not fixed here (Q3); R8 —
   tests above; R1/R2/R3/R4/R6/R9 not affected (no endpoint, no schema, no error shape change).

## Specialist input used
`consult-security-architect.md`:
- Adopted: rec. 1 (logger filter in `app/core/access_log.py`, idempotent install from `create_app()`); rec. 2 (rewrite
  only `args[2]`, cut at first `?`, fail-closed fallback, always `True`); rec. 3 (`--ws none` in Dockerfile and
  `make dev`) — extended to `docker-compose.yml:20`, the repo's third uvicorn launch; rec. 5 (line content unchanged);
  rec. 6 tests (a)-(f); rec. 7 docs content.
- Rejected (with the consultant): `--no-access-log` + own middleware (must log 500s itself because
  `ServerErrorMiddleware` sits outside `RequestIdMiddleware`, misses uvicorn-level parse errors, more High-path code);
  `--log-config` (replaces uvicorn's config; a launch forgetting the flag leaks).
- Finding 11 (no root handler for `app.*` INFO logs) → Q3, not in this diff.

## Assumptions
- **Hotspot `app/main.py`** with ADM-048 (batch 2026-11-29-1, PLANNING): both edit `create_app()`. ADM-047 adds one
  import (alphabetical, `app.core.access_log` sorts first among the `app.core` imports) and one call right after
  `settings = ...`; it does not touch `register_error_handlers(app)` or middleware order. Whichever merges second
  rebases; conflict, if any, is limited to the import block.
- Logger-level filters run in `Logger.handle` before any handler, so they apply to uvicorn's stdout handler and to
  pytest's `caplog` alike; uvicorn's `dictConfig` (`config.py:398`) runs before `app.main` is imported (consult
  finding 4), so the filter is installed after it in both the normal and the `--reload` launch.
- In production, migrations run in a separate process (`Dockerfile:16-17`), so Alembic's `fileConfig` never disables
  `uvicorn.access` in the API process; in tests the fixture re-enables it.
- The production compose in `mmlabs-online/deployment` uses the image CMD (not verifiable from here) — listed under Ming
  verification.
- `--ws none` has no functional cost: no route uses WebSockets (`app/` has no `@websocket` / `WebSocketRoute`; the
  implementer confirms with `grep -rn -i websocket app/` and records it in impl-log).
- `--reload` worker processes are covered because each child imports `app.main` (module-level `app = create_app()`).
- Size: ~60 lines code + ~120 lines tests + docs — one cycle, no split.

## Blocking questions
None (defaults below are applied; Status READY).

## Blocking questions for Ming
1. **Add `--ws none` in this ticket?** It closes the second leak (`uvicorn.error` logs `"WebSocket <path>?<query>"` for
   any request with `Upgrade: websocket`). Default: **yes**, in `Dockerfile`, `make dev` and `docker-compose.yml`.
2. **Add request id, duration or the real client IP (`CF-Connecting-IP`) to the access line?** Default: **no** —
   ticket scope keeps the line as it is; a separate follow-up ticket if wanted.
3. **Finding for Ming (not fixed here):** `app/` configures no root-logger handler (no `basicConfig` / `dictConfig`),
   so `app.*` INFO lines that `docs/deploy.md` relies on (`email_sender=`, `attachment_store=`, `jwt_keys_loaded`,
   `token_issued`, `email_quota_exceeded`, …) probably never reach `docker compose logs` (only WARNING+ via Python's
   last-resort handler). Default: **separate follow-up ticket** (ADM-xxx, High: `app/core/`); first check prod with
   `docker compose -p org-admin-api logs --since 24h org-admin-api | grep -E 'email_sender=|jwt_keys_loaded'`.

## Split proposal
None.
