.PHONY: install dev db-up db-down migrate migration grant-super-admin register-app set-admin-origins cleanup usage-events-purge openapi lint format typecheck test check

install:        ## Install deps (incl. dev)
	uv sync

dev:            ## Run the API with auto-reload
	uv run uvicorn app.main:app --reload --ws none

db-up:          ## Start local Postgres via docker compose
	docker compose up -d db

db-down:
	docker compose down

migrate:        ## Apply migrations
	uv run alembic upgrade head

migration:      ## Create a migration: make migration m="add users"
	uv run alembic revision --autogenerate -m "$(m)"

grant-super-admin:  ## Grant admin:super-admin: make grant-super-admin email=you@example.com
	@test -n "$(email)" || { echo "usage: make grant-super-admin email=you@example.com"; exit 64; }
	@uv run python -m app.cli grant-super-admin --email '$(email)'

register-app:  ## Register/update an app: make register-app ARGS='--key x --name X --origin https://x.mmlabs.online'
	@test -n "$(ARGS)" || { echo "usage: make register-app ARGS='--key <key> --name <name> --origin <origin> ...'"; exit 64; }
	@uv run python -m app.cli register-app $(ARGS)

set-admin-origins:  ## Set the admin app origins: make set-admin-origins ARGS='--origin https://admin-portal.mmlabs.online'
	@test -n "$(ARGS)" || { echo "usage: make set-admin-origins ARGS='(--origin <origin> ... | --clear) [--dry-run]'"; exit 64; }
	@uv run python -m app.cli set-admin-origins $(ARGS)

cleanup:  ## Email retention cleanup: make cleanup [ARGS=--dry-run]
	@uv run python -m app.cli cleanup $(ARGS)

usage-events-purge:  ## Usage event purge, dry run by default: make usage-events-purge [ARGS=--apply]
	@uv run python -m app.cli usage-events-purge $(ARGS)

openapi:  ## Write the OpenAPI document: make openapi [OUT=path]
	@uv run python -m app.cli openapi $(if $(OUT),--output $(OUT))

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run mypy app

test:
	uv run pytest -q

check: lint typecheck test   ## Everything CI runs
