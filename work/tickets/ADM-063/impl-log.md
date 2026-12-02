## Attempt 1 — 2026-12-02

Environment: local Postgres 16 via `service postgresql` (no Docker), databases `org_admin` and `org_admin_test`, user postgres/postgres.

### Files touched
| File | Required because |
|---|---|
| `app/core/cache_control.py` (new) | `ensure_no_transform` + pure-ASGI `CacheControlMiddleware` (scope 1) |
| `app/main.py` | adds the middleware as the outermost user middleware |
| `app/core/cors.py` | D-e: removed the `no-store` default; docstring sentence |
| `app/core/etag.py` | `parse_if_match`: only absent (`None`/`[]`) is unconditional; blank values give `IfMatch()` (412); docstring + `IF_MATCH_DESCRIPTION` |
| `app/core/openapi.py` | `ETag` response header on every 412 |
| `docs/spec-v1.md` | dated ADM-063 note after the ADM-024 note (line 42) |
| `tests/test_cache_control.py` (new) | unit, middleware and API tests from the plan |
| `tests/test_etag.py`, `tests/test_openapi_contract.py`, `tests/test_cors.py` | per plan |
| ~36 other `tests/test_*.py` | mechanical `Cache-Control` expectation update (`no-store` -> `no-store, no-transform`, `no-cache` -> `no-cache, no-transform`, JWKS) via sed |

### Tests added / changed
- `tests/test_cache_control.py`: ensure_no_transform matrix, middleware single line / streaming / non-http, 5-resource GET+write headers, blank `If-Match` 412 (3 values x 5 resources; confirms FastAPI delivers an empty header as `[""]`), absent/`*`/weak unchanged, list/404/422/unknown path, preflight (admin + identity), 500 outside CORS scopes, JWKS + catalog 200/304.
- `tests/test_etag.py`: absent now `None`/`[]`; `test_parse_if_match_blank_fails`; `test_parse_if_match_empty_element_in_list`.
- `tests/test_openapi_contract.py::test_every_412_declares_etag`.
- `tests/test_cors.py`: bare CORS layer adds no `cache-control` (renamed `test_no_store_added_when_absent` -> `test_cors_layer_adds_no_cache_control`).
- Attachment content and machine-credential responses are covered by the updated existing assertions (`test_bug_report_attachments_download.py`, `test_usage_read_api.py`), not by new dedicated tests.

### Checks (actual output summary)
- `ruff check .`: 13 errors, all in `.github/scripts/risk_tier.py` (kit-managed file, identical on the untouched tree, not mine). `ruff check app tests`: all passed. `ruff format --check app tests`: 426 files already formatted.
- typecheck: `mypy app` Success: no issues found in 220 source files
- test: `pytest -q`: 4710 passed, 2 warnings in 978s
- Because the pre-existing lint errors fail `make lint`, `make check` stops there; I ran the remaining steps (format, mypy, pytest) separately.

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- `ruff check .` fails on kit-managed `.github/scripts/risk_tier.py` (13 E501-type errors); fix in spaceM project-kit or exclude it in ruff config.
- Plan follow-ups: route-registry test allow-listing cacheable `Cache-Control`; 500 raised inside a user middleware escapes the ADM-048 envelope.
- `docs/spec-v1.md:72` repeats the ADM-024 note; the ADM-063 note was added only after line 41.

### Scope self-check
- Could the diff be smaller? No.
- Diff size: see `git diff --stat`.
