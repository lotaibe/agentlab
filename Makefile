.PHONY: setup test lint scenarios

setup:
	uv sync

test:
	uv run pytest -q

lint:
	uv run ruff check .
	uv run ruff format --check .

scenarios:
	uv run agentlab generate --count 50 --seed 7 --db data/scenarios.db
