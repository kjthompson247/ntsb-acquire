
# ntsb-acquire AGENTS.md

## Mission
This repository implements the acquisition layer for NTSB investigations:
- CAROL metadata discovery
- docket enumeration
- selective artifact download
- promotion into ntsb-report-flow

This repo DOES NOT perform:
- text extraction
- OCR
- embedding
- downstream structuring

## Core Principles
- deterministic behavior is mandatory
- idempotent reruns are required
- manifests are append-only and auditable
- acquisition state is separate from corpus state
- content-addressed storage is required for downloaded files

## Architecture Constraints
- CAROL is the source of truth for investigation metadata
- NTSB docket pages are the source of truth for artifact inventory
- blob storage is the source of truth for file bytes
- promotion manifest is the source of truth for corpus admission

## Coding Rules
- never collapse modules into a single file
- keep files small and focused
- prefer explicit code over abstraction
- avoid hidden state and side effects
- normalize before hashing
- do not rely on timestamps alone for change detection

## Dependency Rules
- Python MUST be exactly 3.12.13
- dependencies MUST be pinned exactly
- no use of global Python environment
- uv.lock must be respected

## HTTP / Scraping Rules
- implement rate limiting
- implement retries with backoff
- handle 429 and 5xx correctly
- do not use browser automation unless absolutely required

## Data Handling Rules
- never overwrite blobs; use content hashes
- never mutate manifest history
- always record acquisition actions in manifest
- ensure re-runs do not duplicate work

## Integration Rules
- do not break ntsb-report-flow inputs
- use promotion layer as the ONLY integration point
- do not modify downstream schemas without adapters

## Development Workflow
- implement in small steps
- run tests before stopping
- run ruff and mypy before stopping
- prefer fixture-based tests over live HTTP

## What NOT to Do
- do not implement OCR
- do not build full historical backfill initially
- do not mix acquisition with extraction or modeling
- do not introduce non-deterministic heuristics
