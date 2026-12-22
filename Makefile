# Short commands for this repository. Run `make` to list them.
.DEFAULT_GOAL := help
.PHONY: help setup dev check fix

help: ## List the commands
	@grep -E '^[a-z-]+:.*## ' $(firstword $(MAKEFILE_LIST)) | awk -F ':.*## ' '{printf "  make %-10s %s\n", $$1, $$2}'

setup: ## Install everything and turn on the commit message check
	git config core.hooksPath .githooks
	uv sync --all-extras

dev: ## Start the server on port 8000 and restart it after each change
	uv run uvicorn research_bridge.api:app --port 8000 --reload

check: ## Run every check: style, formatting, types and tests
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	uv run pytest

fix: ## Correct formatting and simple problems
	uv run ruff check --fix .
	uv run ruff format .
