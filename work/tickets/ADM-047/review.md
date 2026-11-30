## Attempt 1 — 2026-11-30
Verdict: PASS

Reviewed: commit a963859 (diff vs c5d59f1), branch `claude/festive-volta-rikup7`. Risk tier: **high**
(`python3 -I .github/scripts/risk_tier.py --base origin/main` → `high`; `app/core/**`, `Dockerfile`,
`docker-compose.yml`). High: Ming merges, never an agent.

### Checks (run by reviewer)
- `uv run ruff check app tests migrations` — All checks passed!
- `uv run ruff format --check app tests migrations` — 453 files already formatted
- `uv run mypy app` — Success: no issues found in 217 source files
- `uv run pytest -q` (local Postgres, org_admin_test) — 4602 passed, 2 warnings in 764.60s; exit=0 (matches impl-log: 4602 passed)
- `uv run alembic check` (local dev DB) — No new upgrade operations detected.
- `python3 -I .github/scripts/risk_tier.py --base origin/main` — `high`
- Manual, real server (httptools, the `auto` choice: `httptools 0.9.0` installed):
  `uv run uvicorn app.main:app --ws none --port 8011`
  - `GET /healthz?x=secret@a.b` → `127.0.0.1:41390 - "GET /healthz HTTP/1.1" 200 OK`
  - `GET /nope?token=s3cr3t` → `127.0.0.1:41400 - "GET /nope HTTP/1.1" 404 Not Found`
  - `GET /healthz?ws=leak@a.b` with `Upgrade: websocket` → `WARNING: Unsupported upgrade request.`,
    `WARNING: No supported WebSocket library detected…`, `"GET /healthz HTTP/1.1" 200 OK` (no path/query on `uvicorn.error`)
- Manual, `--reload` + h11: `uv run uvicorn app.main:app --reload --ws none --http h11 --port 8012`,
  `GET /healthz?email=a@b.c` → `"GET /healthz HTTP/1.1" 200 OK` (reloader child imports `app.main`, filter active).

### uvicorn source check (installed `.venv`, uvicorn 0.54.0)
- `protocols/http/h11_impl.py:477-484` and `protocols/http/httptools_impl.py:482-489`: `access_logger.info('%s - "%s %s HTTP/%s" %d', client_addr, method, get_path_with_query_string(scope), http_version, status)` — the path+query is `args[2]` in both. Same shape in `zttp_impl.py:464-471` and `zttp_h2_impl.py:477-484` (not selectable via `auto`, `protocols/http/auto.py`).
- `protocols/utils.py:58-62`: path is `urllib.parse.quote(scope["path"])` (a literal `?` becomes `%3F`) + `"?" + query`, so the first `?` is the delimiter — `_strip` at `app/core/access_log.py:20-21` is correct.
- `logging.py:97-105`: `AccessFormatter.formatMessage` unpacks exactly 5 args; the filter keeps the 5-tuple (`app/core/access_log.py:29-30`).
- `h11_impl.py:57` / `httptools_impl.py:61`: `access_log = hasHandlers()` — unaffected by a logger filter.
- `config.py:60`: `--ws none` → `ws_protocol_class = None`; `h11_impl.py:155-170` / `httptools_impl.py:155-184` then never upgrade, so the `websockets*_impl.py` `uvicorn.error` lines with `get_path_with_query_string` are unreachable.

### Acceptance criteria
- [x] Request with query string → access line has no `?` / email — evidence: `tests/test_access_log.py:39-66` `test_access_line_drops_query_string` (5 params, passed); `:69-92` `test_access_formatter_output_has_no_query` (exact `203.0.113.7:5000 - "GET /api/v1/users HTTP/1.1" 200 OK`); manual run above.
- [x] Method, path, status kept — evidence: `tests/test_access_log.py:65-66`, `:92`, `:102-108` `test_access_line_without_query_unchanged` (args tuple identical); `app/core/access_log.py:30` changes only `args[2]`.
- [x] Every route — evidence: filter is on the `uvicorn.access` logger, path-agnostic (`app/core/access_log.py:39-43`); params cover `/api/v1/users`, `/healthz`, `/api/v1/apps/foo/roles`, a 404 path, `/?a=1?b=2`; manual 200 and 404 lines above.
- [x] Filter only on `uvicorn.access` — evidence: `app/core/access_log.py:17,40`; `tests/test_access_log.py:148-151` `test_filter_only_on_uvicorn_access` (root, `app.main`, `uvicorn.error`, `uvicorn`).
- [x] Keeps uvicorn's 5-tuple, `AccessFormatter` works — evidence: `tests/test_access_log.py:69-92` uses the real `uvicorn.logging.AccessFormatter`.
- [x] Fail-closed fallback, never drops a line — evidence: `app/core/access_log.py:31-36` (other tuples / mappings: cut every str; always `return True`); `tests/test_access_log.py:111-145` (6 params incl. 3-tuple, 6-tuple, non-str `args[2]`, dict, `()`, `None`).
- [x] Idempotent install — evidence: `app/core/access_log.py:41-42`; `tests/test_access_log.py:95-99`.
- [x] Works with `--reload` — evidence: installed from `create_app()` (`app/main.py:55`), which runs at module import in every process that loads `app.main:app`; uvicorn's `dictConfig` runs before the import and does not clear logger filters; manual `--reload` run above.
- [x] `--ws none` in all three launch paths — evidence: `Dockerfile:18`, `Makefile:7`, `docker-compose.yml:20`; `tests/test_access_log.py:154-164` `test_launch_commands_disable_websockets`. No WebSocket routes in `app/` (impl-log grep).
- [x] App loggers and request-id unchanged — evidence: `app/core/request_id.py` not in the diff; no handler/level/propagate change (`app/core/access_log.py:39-43`); full suite green incl. `tests/test_request_id.py` and caplog tests.
- [x] `docs/deploy.md` says what the access log contains — evidence: `docs/deploy.md:345-353` "Access log (ADM-047)".

### Scope
Changed files vs c5d59f1: `Dockerfile`, `Makefile`, `app/core/access_log.py`, `app/main.py`, `docker-compose.yml`,
`docs/deploy.md`, `tests/test_access_log.py`, `work/tickets/ADM-047/impl-log.md` — all in plan.md's file list.
`app/main.py` diff is exactly one import (line 10) and one call (line 55), as planned (ADM-048 hotspot). The other
`work/**` files in `origin/main...HEAD` are orchestrator board/batch commits, not implementation.

### Issues
None.

### Rules (CLAUDE.md)
No violations found. R5/R11: query strings (emails, tokens) no longer reach the access log. R1/R2/R3/R4/R6/R9 not
affected (no endpoint, schema or error-shape change). R7: in plan. R8: checks green, new behaviour tested.

### Blockers from review agents
None — appsec-engineer `security-review.md` Attempt 1: PASS, no 🔴/🟡.

### Nits (do not block)
- 🟢 `docs/deploy.md:350-351` says an upgrade request is logged as an access line plus `Unsupported upgrade request.`; with `--ws none` uvicorn also logs a second, misleading warning `No supported WebSocket library detected. Please use "pip install 'uvicorn[standard]'"…` (`h11_impl.py:160-164`, `httptools_impl.py:160-164`; seen in the manual run). Worth one clause so on-call does not "fix" it by removing `--ws none`.
- 🟢 `tests/test_access_log.py:56`: the explicit `create_app()` call in (a) is redundant (the module-level `app = create_app()` in `app/main.py` already installed the filter at import); harmless, and the tests still fail if `create_app()` stops installing it, since that is the only install path.

### Follow-ups (out of scope)
- Plan Q3: no root-logger handler for `app.*` INFO logs (`email_sender=`, `jwt_keys_loaded`, …) — separate High ticket (`app/core/`).
- Ming: confirm the `mmlabs-online/deployment` compose for `org-admin-api` has no `command:` override of the image CMD; if it does, add `--ws none` there (plan "Ming verification after merge").
- Ming verification after merge (from plan): after the next release deploy, `docker compose -p org-admin-api logs --since 1h org-admin-api | grep -c '?'` shows no access line with a query string; `curl 'https://api.mmlabs.online/healthz?probe=1'` logs as `"GET /healthz HTTP/1.1" 200`.
