# One command per task. Run `make help` to list them.
.DEFAULT_GOAL := help
.PHONY: help setup format lint typecheck test check

help:  ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

setup:  ## Install Python deps and git hooks
	uv sync
	uv run pre-commit install --install-hooks

format:  ## Auto-format and auto-fix code
	uv run ruff format .
	uv run ruff check --fix .

lint:  ## Lint without changing files
	uv run ruff format --check .
	uv run ruff check .

typecheck:  ## Static type check
	uv run mypy

test:  ## Run unit tests
	uv run pytest

check: lint typecheck test  ## Everything CI runs
	uv run pre-commit run --all-files
