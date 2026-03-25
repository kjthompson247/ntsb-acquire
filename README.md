# ntsb-acquire

Acquisition layer for CAROL metadata, NTSB docket enumeration, selective artifact download, and promotion into ntsb-report-flow.

## Phase 1 Scope

This repository is currently in Phase 1: bootstrap plus the core deterministic runtime contract.

Phase 1 includes:

- `uv`-managed packaging and locked dependencies
- typed config loading with explicit precedence
- side-effect-free path computation
- structured logging
- typed core models
- deterministic normalization and hashing helpers
- append-only manifest primitives
- a callable CLI with a minimally functional `doctor`

Phase 1 intentionally does not include:

- SQLite schema or current-state tables
- docket parsing
- selection rules
- blob storage
- promotion behavior
- live network behavior

## Configuration Precedence

Configuration resolves in this order:

1. explicit CLI arguments
2. environment variables
3. `.env`
4. repo defaults

Repo defaults are local-first and resolve under `./data`.

## Runtime Layout Defaults

The default runtime roots are:

- `./data/acquisition/state`
- `./data/acquisition/raw`
- `./data/acquisition/normalized`
- `./data/acquisition/blobs`
- `./data/acquisition/manifests`
- `./data/acquisition/logs`
- `./data/corpus/raw`

Phase 1 computes these paths but does not create them unless a future command explicitly mutates state.

## Workflow

Set up the project with `uv` only:

```bash
uv sync --group dev
```

Inspect the CLI without initializing config, state, or network clients:

```bash
uv run ntsb-acquire --help
```

Run the Phase 1 checks:

```bash
uv run pytest
uv run ruff check .
uv run mypy src
```

## Command Behavior

- All commands are callable without network access.
- `--help` works without initializing config, SQLite, or HTTP clients.
- Commands return deterministic structured output.
- Commands do not mutate state in Phase 1 unless explicitly invoked.
- `doctor` performs minimal validation of Python version, config loading, and computed paths.

## Ordered Build Sequence

The repository is being built in this order:

1. packaging/tooling/config/bootstrap
2. paths and logging
3. models, normalize, hashing, manifests
4. CLI wiring
5. tests
6. lockfile generation
7. validation sweep
