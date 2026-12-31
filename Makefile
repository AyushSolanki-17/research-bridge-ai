# Short commands for this repository. Run `make` to list them.
.DEFAULT_GOAL := help
# The local database in compose.yaml. Set DATABASE_URL to use another one.
export DATABASE_URL ?= postgresql://research_bridge:local-only@127.0.0.1:5433/research_bridge

.PHONY: help setup dev workspace db db-server backup restore migration check fix

workspace: db ## Start search, projects and tickets on port 8000. Needs Docker
	APP_MODE=personal uv run python -m research_bridge.workspace --reload

db: db-server ## Build the local database, or upgrade it
	uv run python -m research_bridge.workspace.database

db-server: ## Start the local database server. Needs Docker
	docker compose up --detach --wait

backup: db-server ## Save the local database in ~/.research-bridge/backups
	uv run python -m research_bridge.workspace.database backup

restore: db-server ## Put a backup back: make restore file=~/.research-bridge/backups/...
	@test -n "$(file)" || { echo 'Name the backup: make restore file=~/.research-bridge/backups/...'; exit 1; }
	uv run python -m research_bridge.workspace.database restore "$(file)"

migration: ## Start a database change: make migration name="add projects"
	@test -n "$(name)" || { echo 'Give it a name: make migration name="add projects"'; exit 1; }
	uv run alembic revision -m "$(name)"
	uv run ruff format src/research_bridge/workspace/database/migrations

help: ## List the commands
	@grep -E '^[a-z-]+:.*## ' $(firstword $(MAKEFILE_LIST)) | awk -F ':.*## ' '{printf "  make %-10s %s\n", $$1, $$2}'

setup: ## Install everything and turn on the commit message check
	git config core.hooksPath .githooks
	uv sync --all-extras

dev: ## Start the server on port 8000 and restart it after each change
	uv run uvicorn research_bridge.api:app --port 8000 --reload

check: db-server ## Run every check: style, formatting, types and tests
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	uv run pytest

fix: ## Correct formatting and simple problems
	uv run ruff check --fix .
	uv run ruff format .
