## Attempt 1 — 2026-12-02
Verdict: PASS

### Checks (run by reviewer)
- `make lint` / `uv run ruff check .` — exit 1, "Found 13 errors", every one in `.github/scripts/risk_tier.py`. `uv run ruff format --check .` — "1 file would be reformatted, 518 files already formatted"; that file is also `.github/scripts/risk_tier.py`. This failure exists before this diff: `git diff origin/main -- .github/scripts/risk_tier.py` is empty, `pyproject.toml` is unchanged, and the last change to the file is merge #75 (2026-11-20). GitHub CI on `main` (`gh run list --branch main --workflow ci.yml`: runs 46548618256, 46548580104 and 46404122666) already fails at `make lint` on the same file. The diff adds no lint or format error. The file is kit-managed (CLAUDE.md Workflow), so fixing it is outside this ticket (R7). The implementer's claim is true. Judgement: this does not block ADM-063, but `make check` cannot pass on any branch until the file is fixed in project-kit. See Follow-ups.
- `uv run mypy app` — Success: no issues found in 220 source files.
- `uv run pytest -q` (full suite, reviewer run) — exit 0, 4710 passed, 2 warnings in 982.79s. This matches impl-log.
- `alembic check` — not applicable (no `migrations/` or model change).

### Acceptance criteria
- [x] AC1: the 5 ETag resources (bug report, organization, entitlement, role permissions, usage metric) answer GET and PATCH/PUT with `no-store, no-transform` and a strong `ETag` matching `^"[0-9]+"$`. Evidence: `tests/test_cache_control.py::test_etag_resources_no_store_no_transform[*]` (5 params), passed.
- [x] AC2: responses without an ETag carry `no-transform`, and a handler's `no-store` becomes `no-store, no-transform`. Evidence: `test_list_404_422_no_transform` covers a list, a 404, a 422 and an unknown path. `test_preflight_no_transform` covers preflights on the admin and identity scopes. `test_unhandled_500_no_transform` covers the ADM-048 500. Attachment content is covered by `tests/test_bug_report_attachments_download.py::test_download_headers`. A machine-credential route is covered by `tests/test_usage_read_api.py::test_read_all_active_metrics`. `test_cacheable_routes_keep_policy` shows JWKS 200/304 → `public, max-age=300, no-transform` and the role catalog 200/304 → `no-cache, no-transform` (D-b, D-c). The middleware matrix and single-line tests are `test_ensure_no_transform_matrix` and `test_middleware_single_header_line`. All passed.
- [x] AC3: a blank `If-Match` (`""`, `" , "`, `" "`) on each of the 5 writes → 412 `precondition_failed`, with the current `ETag` and the row unchanged. Evidence: `test_blank_if_match_412` (15 params). It also proves FastAPI delivers an empty header as a value, not `None`. Absent, `*` and weak behaviour is unchanged: `test_if_match_absent_star_weak_unchanged`. Unit tests: `tests/test_etag.py::test_parse_if_match_blank_fails`, `test_parse_if_match_empty_element_in_list`, `test_parse_if_match_absent` (`None`, `[]`). All passed.
- [x] AC4: every 412 in OpenAPI declares `ETag`. Evidence: `app/core/openapi.py:44-45` and `tests/test_openapi_contract.py::test_every_412_declares_etag` (≥5 operations), passed. There is no separate snapshot file; this test is the contract check named in the plan.
- [x] AC5: the spec note is at `docs/spec-v1.md:42`. For `make check`, see Checks: mypy and pytest are green; lint is red only because of the file described above.
- Ming verification after merge (not verified here, carry to the PR):
  - Through Cloudflare, `curl -s -D - -o /dev/null -H 'Accept-Encoding: gzip, br' -H 'Authorization: Bearer <staff token>' https://api.mmlabs.online/api/v1/bug-reports/<id>` shows no `content-encoding`, `cache-control: no-store, no-transform`, and `etag: "<digits>"` (no `W/`). Record the result under Handoff.
  - In admin-pan, "Mark done" on a bug report is enabled and saves.

### Issues
None.

### Scope
Every changed file is in the plan's file list. The 36 test files contain only `Cache-Control` expectation changes, checked by grepping the diff for any other changed line (only one line re-wrapped by the formatter in `tests/test_unhandled_errors.py:152`). `work/backlog.md`, `work/ming-todo.md` and the `work/tickets/ADM-063/*` files are loop bookkeeping. No router or `app/modules/admin_auth/deps.py` change. The High paths in the diff (`app/core/cache_control.py`, `cors.py`, `etag.py`, `openapi.py`, `app/main.py`) are all named in the approved plan (M-14, D-a…D-f).

### Rules (CLAUDE.md)
No violations found.
- R1: the middleware is HTTP-only. The service layer is untouched: a blank `If-Match` reaches the existing `IfMatch()` → `PreconditionFailedError` path.
- R6: no new status code.
- R7: the routers' hand-set `no-store` is left alone and normalised centrally.
- R9: the blank-`If-Match` change is accepted under D-f and recorded in the spec.
- R11: identity responses keep `no-store`, now on preflights as well.
- Middleware order is correct: `app/main.py:89` adds `CacheControlMiddleware` last, so it is outermost. The preflight test proves this.

### Blockers from review agents
None. No `security-review.md` exists for this ticket; the orchestrator should run appsec if `security` in Areas triggers it.

### Nits (do not block)
- `app/core/cache_control.py:17`: `ensure_no_transform` splits on commas without regard to quoted directive values. A value such as `private="a, no-transform"` would count as already having `no-transform`. No route sends quoted values today.
- `docs/spec-v1.md:72` repeats the ADM-024 note, but the ADM-063 note is added only at line 42 (impl-log already lists this).
- The plan named separate `test_attachment_content_no_transform` and `test_machine_credential_route_no_transform` tests. Updated existing assertions cover both cases instead. This is acceptable, but the attachment 404 case has no `no-transform` assertion of its own; the generic 404 path covers it.

### Follow-ups (out of scope)
- Fix `.github/scripts/risk_tier.py` in spaceM project-kit, or exclude it from ruff. It makes `make lint` and `make check` fail and keeps CI on `main` red: 13 ruff errors and a format diff. Ming should know that this PR's CI will also show red at lint for this reason alone.
- From the plan: a route-registry test that allow-lists cacheable `Cache-Control` values (JWKS and the role catalog only).
- From the plan: a 500 raised inside a user middleware (CORS origin registry) escapes the ADM-048 envelope. It also misses `no-transform`, because Starlette's `ServerErrorMiddleware` sits outside `CacheControlMiddleware`.
