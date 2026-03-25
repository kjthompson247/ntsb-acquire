setup:
	uv sync --group dev

format:
	uv run ruff format .

lint:
	uv run ruff check .

typecheck:
	uv run mypy src

test:
	uv run pytest

check:
 	lint typecheck test

all: 
	format check

test-fast:
	uv run pytest -q