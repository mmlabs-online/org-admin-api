## Attempt 1 — 2026-11-30

### Files touched
| File | Required because |
|---|---|
| `app/core/access_log.py` (new) | `AccessLogQueryFilter` + idempotent `install_access_log_filter()` cut `args[2]` at the first `?` (AC 1-3) |
| `app/main.py` | one import + one `install_access_log_filter()` call at the top of `create_app()` (no other change; ADM-048 hotspot) |
| `Dockerfile` | CMD `--ws none` (closes the `uvicorn.error` WebSocket path+query leak) |
| `Makefile` | `dev` recipe `--ws none` |
| `docker-compose.yml` | `api.command` `--ws none` (third launch path) |
| `docs/deploy.md` | "Access log (ADM-047)" paragraph (AC 5) |
| `tests/test_access_log.py` (new) | tests (a)-(f) + no-other-logger check |

### Tests added / changed
- `tests/test_access_log.py`: `test_access_line_drops_query_string` (5 params), `test_access_formatter_output_has_no_query`, `test_install_twice_adds_one_filter`, `test_access_line_without_query_unchanged`, `test_odd_args_fall_back_to_cut_every_str` (6 params), `test_filter_only_on_uvicorn_access`, `test_launch_commands_disable_websockets` = 16 tests. The `access_logger` fixture re-enables `uvicorn.access` (Alembic `fileConfig` disables it) and restores its filters.
- `grep -rn -i websocket app/`: no WebSocket routes, so `--ws none` has no functional cost.

### Checks (actual output summary)
- ruff check app tests migrations: All checks passed
- ruff format --check: 453 files already formatted
- mypy app: Success: no issues found in 217 source files
- pytest -q: 4602 passed, 2 warnings in 739.76s
- alembic check (local dev DB): No new upgrade operations detected

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- Plan Q3: no root-logger handler for `app.*` INFO logs; separate High ticket.
- Verify the `mmlabs-online/deployment` compose has no `command:` override of the image CMD (else add `--ws none` there).

### Scope self-check
- Could the diff be smaller? No.
- Diff size: ~+25 / -3 lines in existing files, plus new `access_log.py` (~40) and test file (~150).
