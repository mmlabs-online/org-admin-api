# Consult — security-architect — ADM-047 (2026-11-29)

**Findings**
- `Dockerfile:18` and `Makefile:7` run uvicorn with its built-in logging config (no `--log-config` / `--no-access-log`); nothing in `app/` touches `uvicorn.access`.
- h11 and httptools log `'%s - "%s %s HTTP/%s" %d'` with args `(client_addr, method, get_path_with_query_string(scope), http_version, status)` (`uvicorn/protocols/http/h11_impl.py:477-484`); `AccessFormatter` unpacks exactly those 5 args (`uvicorn/logging.py:99-105`) — a filter must keep the 5-tuple and rewrite only `args[2]` (`args=()` breaks every line).
- **Second leak:** `uvicorn[standard]` ships `websockets`; its protocol logs `"WebSocket <path>?<query>" 403` on **`uvicorn.error`** (`websockets_impl.py:297-311`) — any client can trigger it with `Upgrade: websocket` + a query. No WebSocket routes exist.
- `config.py:398` runs `dictConfig` in `Config.__init__`; under `--reload` the child configures logging then imports `app.main` — a filter attached in `create_app()` survives with and without reload.
- Client IP is the cloudflared peer (`--no-proxy-headers`, Dockerfile:18); `app/core/client_ip.py` reads `CF-Connecting-IP` only for rate limiting.
- `migrations/env.py:13` `fileConfig` default `disable_existing_loggers=True` — in-process Alembic tests leave `uvicorn.access` disabled.
- Unhandled exceptions become 500 in Starlette's `ServerErrorMiddleware`, outside `RequestIdMiddleware` (`app/core/errors.py:258-260`).
- Out of scope: no root-logger handler in `app/` (no `basicConfig` / `dictConfig`) — `app.*` INFO lines (e.g. `email_sender=`, `token_issued`, relied on by `docs/deploy.md`) probably never reach stdout.

**Recommendations**
1. `logging.Filter` on `uvicorn.access` in new `app/core/access_log.py`, installed by an idempotent `install_access_log_filter()` from `create_app()` — keeps uvicorn's exact status (incl. its 500s and disconnects), no second line, no CLI change for this part.
2. Filter cuts `args[2]` at the first `?` and always returns `True`; if args aren't a 5-tuple, cut every `str` arg at `?` (fail closed, never drop the line).
3. Add `--ws none` to the Dockerfile CMD and `make dev` — closes the WebSocket log path; upgrade requests then go through the filtered access log.
4. Rejected: `--no-access-log` + own middleware (must log 500s itself since `ServerErrorMiddleware` is outside; uvicorn-level parse errors never logged; flag needed in every launch path; more High-path code); `--log-config` (replaces uvicorn's config; a launch forgetting the flag leaks).
5. Keep the line as today (peer IP, method, path, HTTP version, status); no request id, duration or `CF-Connecting-IP` here.
6. Tests: (a) after `create_app()`, re-enable `uvicorn.access`, log uvicorn's exact format/args with `"/api/v1/users?email=a@b.c"` under `caplog.at_level(INFO, logger="uvicorn.access")` — no `?`, no email, `GET`, path and `200` present; (b) format with `uvicorn.logging.AccessFormatter` (tuple-shape regression); (c) install twice → one filter; (d) path without query unchanged; (e) odd-args fallback; (f) `--ws none` in the Dockerfile CMD.
7. `docs/deploy.md`: line fields, query strings never logged, Cloudflare/cloudflared still see full URLs.

**Risks**
- A later `dictConfig` configuring `uvicorn.access` after import (gunicorn, `uvicorn.run(app_obj)`, a log config) wipes filters — test (b) + comment.
- uvicorn upgrade changing the args layout — fallback + test (b).
- Paths stay in the line (today UUIDs / keys / versions only) — reviewers reject email-bearing path params.

**Open questions for Ming (defaults)**
1. Add `--ws none` — yes, in this ticket.
2. Request id, duration or real client IP in the line — no, follow-up.
3. Missing root handler for `app.*` INFO logs — separate follow-up, check prod `docker compose logs` first.
