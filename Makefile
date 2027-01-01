# Short commands for this repository. Run `make` to list them.
.DEFAULT_GOAL := help
# The local database in compose.yaml. Set DATABASE_URL to use another one.
MAIN_DATABASE_URL := postgresql://research_bridge:local-only@127.0.0.1:5433/research_bridge
export DATABASE_URL ?= $(MAIN_DATABASE_URL)

# Name a try database after the parent work folder (or this folder if not inside .worktrees).
TRY_DB := $(shell python3 -c "import pathlib, re; p = pathlib.Path.cwd(); name = p.parent.name if p.parent.parent.name == '.worktrees' else p.name; slug = re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_'); print(('try_' + slug)[:63])")
TRY_DATABASE_URL := postgresql://research_bridge:local-only@127.0.0.1:5433/$(TRY_DB)

.PHONY: help setup start try try-clean db db-server backup restore migration reset-password check-connection connect check fix

start: db ## Start the server on port 8000. Needs Docker
	APP_MODE=personal uv run python -m research_bridge_server --reload

try: db-server ## Start an isolated copy using a work-folder database on port 8100+
	@DATABASE_URL="$(TRY_DATABASE_URL)" uv run python -m research_bridge_server.database
	@port=$$(python3 -c "import socket; ports = range(8100, 8200); print(next(p for p in ports if socket.socket().connect_ex(('127.0.0.1', p)) != 0))"); \
	echo "Starting try server on http://127.0.0.1:$$port with database $(TRY_DB)"; \
	FILES_DIR="$$HOME/.research-bridge/$(TRY_DB)_files" DATABASE_URL="$(TRY_DATABASE_URL)" APP_MODE=personal uv run python -m research_bridge_server --reload --port "$$port"

try-clean: db-server ## Remove only this work folder's try database
	@uv run python -c "import psycopg; conn = psycopg.connect('postgresql://research_bridge:local-only@127.0.0.1:5433/postgres', autocommit=True); conn.execute('DROP DATABASE IF EXISTS $(TRY_DB) WITH (FORCE)'); conn.close()"
	@rm -rf "$$HOME/.research-bridge/$(TRY_DB)_files"
	@echo "Removed database $(TRY_DB)"

db: db-server ## Build the local database, or upgrade it
	@if [ -f .git ] && [ "$(DATABASE_URL)" = "$(MAIN_DATABASE_URL)" ]; then \
		echo "Refusing to upgrade the main database from a Git worktree. Use make try instead."; \
		exit 1; \
	fi
	uv run python -m research_bridge_server.database

db-server: ## Start the local database server. Needs Docker
	docker compose up --detach --wait

backup: db-server ## Save the local database in ~/.research-bridge/backups
	uv run python -m research_bridge_server.database backup

restore: db-server ## Put a backup back: make restore file=~/.research-bridge/backups/...
	@test -n "$(file)" || { echo 'Name the backup: make restore file=~/.research-bridge/backups/...'; exit 1; }
	uv run python -m research_bridge_server.database restore "$(file)"

migration: ## Start a database change: make migration name="add projects"
	@test -n "$(name)" || { echo 'Give it a name: make migration name="add projects"'; exit 1; }
	uv run alembic revision -m "$(name)"
	uv run ruff format src/research_bridge_server/database/migrations

reset-password: ## Print a one-time password reset link: make reset-password email=...
	@test -n "$(email)" || { echo 'Give an email: make reset-password email=you@example.org'; exit 1; }
	uv run python -m research_bridge_server.authentication.reset "$(email)"

check-connection: ## Check whether PUBLIC_URL answers properly from outside
	uv run python -m research_bridge_server.core.connection_check "$(PUBLIC_URL)"

connect: ## Add or remove MCP settings in a code folder: make connect repo=/path project=LDM [url=...] [remove=1]
	@test -n "$(repo)" || { echo 'Name the folder: make connect repo=/path project=LDM'; exit 1; }
	@test -n "$(project)" || { echo 'Name the project: make connect repo=/path project=LDM'; exit 1; }
	uv run python -m research_bridge_server.agent_connections.connect_repository --repo "$(repo)" --project "$(project)" $(if $(url),--url "$(url)",) $(if $(filter 1,$(remove)),--remove,)

help: ## List the commands
	@grep -E '^[a-z-]+:.*## ' $(firstword $(MAKEFILE_LIST)) | awk -F ':.*## ' '{printf "  make %-10s %s\n", $$1, $$2}'

setup: ## Install everything and turn on the commit message check
	git config core.hooksPath .githooks
	uv sync --all-extras

check: db-server ## Run every check: style, formatting, types and tests for server and library
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	uv run pytest
	PYTHONPATH=library/src uv run pytest library/tests

fix: ## Correct formatting and simple problems
	uv run ruff check --fix .
	uv run ruff format .
