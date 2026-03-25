# Acquisition Architecture

## Scope

This repository owns the acquisition layer only for `ntsb-acquire`:

- CAROL investigation discovery
- public docket enumeration
- conservative high-value PDF selection
- content-addressed downloads
- copy-based promotion into a downstream-compatible raw corpus tree
- SQLite current state
- append-only JSONL manifests

This repository does not own:

- ingestion into downstream manifest databases
- report parsing
- OCR
- downstream structuring or taxonomy logic
- browser automation

## Architectural Invariants

- Python is exactly `3.12.13`.
- `uv` is the only environment and command runner.
- dependency versions remain pinned exactly as already approved in `pyproject.toml` and `uv.lock`.
- acquisition state is separate from corpus state.
- current-state tables support idempotent reruns.
- manifests are append-only and are never rewritten in place.
- every manifest record includes `run_id`.
- promotion is copy-based only.
- investigation identity is keyed by `ntsb_number`.
- docket identity is keyed by `ntsb_number`.
- `docket_item_id = ntsb:docket_item:{ntsb_number}:{ordinal}:{normalized_title_slug}`.
- source fingerprints are tracked separately from identities.
- every artifact selection decision records `selected`, `rule_version`, `matched_rules`, and `rationale`.

## Runtime Layout

Computed roots remain under the existing `ProjectPaths` contract:

- acquisition state: `data/acquisition/state`
- acquisition raw source captures: `data/acquisition/raw`
- acquisition blob storage: `data/acquisition/blobs`
- acquisition manifests: `data/acquisition/manifests`
- acquisition logs: `data/acquisition/logs`
- downstream-compatible raw corpus tree: `data/corpus/raw`

No phase may write outside acquisition-owned paths except promotion copies into the downstream raw corpus tree.
`data/acquisition/normalized` remains a computed path in `ProjectPaths`, but no phase in this build writes runtime artifacts there.

## Current-State Contracts

SQLite is the current-state authority for acquisition only.
`sql/init.sql` is the authoritative Phase B schema. This document describes the intended behavior and must stay aligned with that file.

Planned tables:

- `investigations_current`
  - primary key: `ntsb_number`
  - required fields: `investigation_id`, `location_json`, `carol_metadata_json`, `first_seen_at`, `last_seen_at`, `last_run_id`
  - optional fields: `project_id`, `mode`, `event_date`, `title`, `case_type`, `source_fingerprint`
- `dockets_current`
  - primary key: `ntsb_number`
  - required fields: `docket_id`, `item_count`, `first_seen_at`, `last_seen_at`, `last_run_id`
  - optional fields: `project_id`, `mode`, `public_url`, `creation_date`, `last_modified`, `public_release_at`, `raw_html_path`, `retrieved_at`, `source_fingerprint`
- `docket_items_current`
  - primary key: `docket_item_id`
  - uniqueness: `(ntsb_number, ordinal)`
  - required fields: `ntsb_number`, `ordinal`, `normalized_title_slug`, `title`, `is_active`, `first_seen_at`, `last_seen_at`, `last_run_id`
  - optional fields: `page_count`, `photo_count`, `display_type`, `view_url`, `download_url`, `source_fingerprint`, `selection_selected`, `selection_rule_version`, `selection_matched_rules_json`, `selection_rationale`
- `downloads_current`
  - primary key: `docket_item_id`
  - foreign keys: `docket_item_id -> docket_items_current.docket_item_id`, `blob_sha256 -> blobs_current.blob_sha256`
  - required fields: `ntsb_number`, `source_url`, `blob_sha256`, `blob_path`, `size_bytes`, `downloaded_at`, `last_run_id`
  - optional fields: `source_fingerprint`, `media_type`, `http_status`
- `blobs_current`
  - primary key: `blob_sha256`
  - required fields: `blob_path`, `size_bytes`, `first_downloaded_at`, `first_run_id`, `last_verified_at`
  - optional fields: `media_type`
- `promotions_current`
  - primary key: `docket_item_id`
  - foreign keys: `docket_item_id -> docket_items_current.docket_item_id`, `blob_sha256 -> blobs_current.blob_sha256`
  - required fields: `ntsb_number`, `blob_sha256`, `promoted_path`, `rule_version`, `matched_rules_json`, `rationale`, `promoted_at`, `last_run_id`

Reruns update current-state rows in place when the same identity is observed again, but they must not duplicate logical records.

Current-state disappearance contract:

- `investigations_current` rows are never tombstoned or deleted by ordinary reruns
- `dockets_current` rows are never tombstoned or deleted by ordinary reruns
- absence of an investigation or docket in a bounded run does not imply deletion, because run scope may be partial
- `docket_items_current` is the only table with disappearance state in this slice
- missing docket items observed during a complete docket enumeration for a known `ntsb_number` are marked `is_active = 0`
- items seen again later are reactivated with `is_active = 1`
- `last_seen_at` changes only when a row is actually observed in a run
- title changes at the same `(ntsb_number, ordinal)` are treated as slot replacement:
  - a new `docket_item_id` is derived from the new slug
  - the current-state record for that ordinal is replaced transactionally so the uniqueness rule remains valid
  - the previous slot contents are not preserved in current state and must instead be recoverable from append-only manifests once those phases emit them

## Manifest Contracts

Append-only JSONL manifests are the audit log. They never replace current state.

Planned manifest files:

- `data/acquisition/manifests/investigation_sync.jsonl`
- `data/acquisition/manifests/docket_enumeration.jsonl`
- `data/acquisition/manifests/selection_decisions.jsonl`
- `data/acquisition/manifests/downloads.jsonl`
- `data/acquisition/manifests/promotions.jsonl`

Required shared fields for every record:

- `run_id`
- `ntsb_number`
- `source`
- `action`
- `recorded_at`
- phase-specific payload fields

Phase emission boundaries:

- Phase B does not emit append-only manifests; it owns only schema initialization and current-state helpers
- manifest emission begins in Phase C once live or mocked acquisition events exist
- later phases may add new phase-specific manifest fields, but they may not drop the required shared fields

Selection manifest records also require:

- `docket_item_id`
- `selected`
- `rule_version`
- `matched_rules`
- `rationale`

Promotion manifest records remain copy-based and must record both source blob path and promoted destination path.

Minimum non-selection manifest shapes:

- investigation sync records:
  - `project_id`, `input_fingerprint`, `changed`
- docket enumeration records:
  - `public_url`, `input_fingerprint`, `output_path`, `changed`
  - `ordered_items_json`
  - `inserted_item_ids`
  - `replaced_item_ids`
  - `deactivated_item_ids`
  - `reactivated_item_ids`
- download records:
  - `docket_item_id`, `output_path`, `content_hash`, `http_status`, `changed`
- promotion records:
  - `docket_item_id`, `content_hash`, `output_path`, `rule_version`, `matched_rules`, `rationale`, `changed`

## Identity And Fingerprinting

- `ntsb_number` is the stable identity for investigations and dockets.
- `docket_item_id` is derived deterministically from `ntsb_number`, ordinal, and normalized title slug.
- `source_fingerprint` is a content or source-shape hash used for change detection and idempotent reruns.
- `blob_sha256` is the byte identity for downloaded files.
- fingerprints are never used as primary identity keys.

Deterministic fingerprint recipes:

- investigation fingerprint:
  - `sha256(canonical_json({ntsb_number, investigation_id, project_id, mode, event_date, title, case_type, location, carol_metadata}))`
- docket fingerprint:
  - `sha256(canonical_json({ntsb_number, docket_id, public_url, item_count, creation_date, last_modified, public_release_at, ordered_item_fingerprints}))`
- docket item fingerprint:
  - `sha256(canonical_json({ntsb_number, ordinal, normalized_title_slug, title, page_count, photo_count, display_type, view_url, download_url}))`
- download source fingerprint:
  - `sha256(canonical_json({docket_item_id, source_url}))`
- blob identity:
  - raw byte SHA-256 only

Collision and change-detection rules:

- a fingerprint change for the same identity updates current state in place
- a fingerprint match for the same identity is a no-op except for run bookkeeping fields required by the phase
- a `(ntsb_number, ordinal)` title change is not a collision; it is a slot replacement that yields a new `docket_item_id`
- missing or duplicate ordinals are handled conservatively:
  - if a docket page does not provide one unique positive integer ordinal per retained item, item identity is considered unstable
  - unstable ordinal sets do not mutate `docket_items_current` for that docket in that run
  - inactive/deactivated decisions are suppressed for that docket in that run
  - the enumeration manifest must record the parse issue and the raw ordered extraction snapshot that led to the suppression

## Conservative Selection Contract

Selection is intentionally narrow and PDF-only in this slice.

Positive signals:

- PDF-like docket item or URL
- likely report, factual attachment, transcript, exhibit, or investigative material with clear document value
- non-trivial page count when available

Negative signals:

- image-only or photo bundle items
- video, audio, zip, spreadsheet, or clearly non-PDF assets
- administrative or low-value noise titles
- duplicates by source URL fingerprint or already-seen blob

Every selection decision must be explicit, deterministic, and auditable through `SelectionDecision`.

## Download And Blob Contract

- downloads use plain HTTP only, with rate limiting and retry/backoff through the shared client layer
- downloaded bytes are verified by SHA-256 before blob registration
- blobs are stored by content hash and never overwritten
- re-downloading identical content must reuse the existing blob path
- download current state records map a selected `docket_item_id` to the observed blob and source URL

Deterministic blob path contract:

- `blob_path = data/acquisition/blobs/sha256/{sha256[0:2]}/{sha256[2:4]}/{sha256}`
- blob paths do not encode the source filename or title
- media type and original filename are metadata, not path components

## Promotion Contract

- promotion copies a blob into the downstream-compatible raw tree
- promotion never mutates the blob store
- destination paths are deterministic from acquisition metadata
- reruns must be safe when the destination already exists with matching content
- promotion does not register anything in downstream databases

Deterministic promotion path contract:

- promoted files live under `{downstream_raw_root}/{ntsb_number}/`
- destination filename is `{docket_item_id}__{blob_sha256[:16]}.pdf`
- promotion path is therefore `{downstream_raw_root}/{ntsb_number}/{docket_item_id}__{blob_sha256[:16]}.pdf`
- promotion copies only selected PDF artifacts

## Module Boundaries

Existing modules remain and are extended in place where appropriate:

- `src/ntsb_acquire/config.py`
  - runtime settings only
- `src/ntsb_acquire/paths.py`
  - path computation only
- `src/ntsb_acquire/models.py`
  - typed data contracts and manifest models
- `src/ntsb_acquire/manifests.py`
  - append-only JSONL helpers only
- `src/ntsb_acquire/normalize.py`
  - normalization and slug generation only
- `src/ntsb_acquire/hashing.py`
  - hashing helpers only
- `src/ntsb_acquire/log.py`
  - structured logging only

New modules by concern:

- `src/ntsb_acquire/db.py`
  - SQLite connection helpers, schema init, UPSERT/read APIs
- `src/ntsb_acquire/http.py`
  - shared HTTP client, rate limiting, retries, response helpers
- `src/ntsb_acquire/identifiers.py`
  - deterministic `docket_item_id`, source fingerprints, blob path helpers
- `src/ntsb_acquire/carol.py`
  - CAROL client, normalization, and sync service
- `src/ntsb_acquire/dockets.py`
  - docket client, HTML parser, normalized enumeration service
- `src/ntsb_acquire/selection.py`
  - conservative PDF selection rules only
- `src/ntsb_acquire/blobs.py`
  - content-addressed download and blob registration flow
- `src/ntsb_acquire/promotion.py`
  - copy-based downstream promotion only
- `src/ntsb_acquire/runtime.py`
  - run context, run_id creation, clock helpers, phase wiring

CLI ownership:

- `src/ntsb_acquire/cli.py`
  - command wiring only
  - no parsing logic, SQL, or rule logic

## Planned CLI Flow

Commands retained:

- `init-db`
- `sync-investigations`
- `enumerate-dockets`
- `download-selected`
- `promote`
- `doctor`

Additional bounded orchestration command in Phase H:

- `run`
  - initializes runtime context
  - runs discovery -> docket enumeration -> selection -> download -> promotion
  - stays within acquisition scope and does not call downstream ingestion or parsing

## Phase Map With File Ownership

### Phase A: architecture/contracts/docs

Architect-owned files:

- `docs/acquisition_architecture.md`
- `README.md` only if a pointer or scope statement needs to change

Acceptance criteria:

- identity keys and fingerprints are explicit
- SQLite tables and manifest files are specified
- module boundaries are explicit and acquisition-only
- no ingestion, OCR, or downstream parsing logic appears in the contract

### Phase B: SQLite current state and model updates

Implementer-owned files:

- `sql/init.sql`
- `src/ntsb_acquire/db.py`
- `src/ntsb_acquire/models.py`
- `src/ntsb_acquire/paths.py` only if new acquisition paths are needed

Verifier-owned files:

- `tests/test_db.py`
- `tests/test_models.py` as needed

Acceptance criteria:

- schema initializes from scratch
- uniqueness constraints enforce the identity contract
- UPSERT behavior is deterministic across reruns
- current-state rows update without duplicating logical records

### Phase C: CAROL discovery

Implementer-owned files:

- `src/ntsb_acquire/http.py`
- `src/ntsb_acquire/identifiers.py`
- `src/ntsb_acquire/carol.py`
- `src/ntsb_acquire/runtime.py`

Verifier-owned files:

- `tests/test_carol.py`
- CAROL fixture files under `tests/fixtures/carol/`

Acceptance criteria:

- investigations normalize to `ntsb_number` identity
- sync writes current state and append-only manifests with `run_id`
- reruns are idempotent for unchanged source payloads
- live endpoint uncertainty does not block mocked tests

### Phase D: docket enumeration

Implementer-owned files:

- `src/ntsb_acquire/dockets.py`
- `src/ntsb_acquire/identifiers.py`
- `src/ntsb_acquire/db.py`

Verifier-owned files:

- `tests/test_dockets.py`
- fixture files under `tests/fixtures/dockets/`

Acceptance criteria:

- docket pages parse into stable ordered item lists
- missing fields are tolerated without identity drift
- noise rows are filtered deterministically
- docket and docket item current state update idempotently

### Phase E: selection rules

Implementer-owned files:

- `src/ntsb_acquire/selection.py`
- `src/ntsb_acquire/models.py`
- `src/ntsb_acquire/dockets.py` only if normalized item fields need expansion

Verifier-owned files:

- `tests/test_selection.py`
- fixture files under `tests/fixtures/selection/` only if needed

Acceptance criteria:

- only conservative PDF candidates are selected
- false positives are explicitly tested down
- every decision records `selected`, `rule_version`, `matched_rules`, and `rationale`
- selection decisions are deterministic across reruns

### Phase F: download + blob store

Implementer-owned files:

- `src/ntsb_acquire/blobs.py`
- `src/ntsb_acquire/http.py`
- `src/ntsb_acquire/db.py`
- `src/ntsb_acquire/manifests.py` only if shared helpers need extension

Verifier-owned files:

- `tests/test_blobs.py`
- fixture files under `tests/fixtures/blobs/` only if needed

Acceptance criteria:

- downloads verify hash before registration
- duplicate bytes do not create duplicate blobs
- reruns reuse existing blob records
- append-only download manifest records include `run_id`

### Phase G: promotion

Implementer-owned files:

- `src/ntsb_acquire/promotion.py`
- `src/ntsb_acquire/db.py`
- `src/ntsb_acquire/paths.py` only if deterministic promotion layout helpers are needed

Verifier-owned files:

- `tests/test_promotion.py`

Acceptance criteria:

- promotion is copy-based only
- destination paths are deterministic
- reruns are safe when destination content already matches
- promotion manifests remain append-only and acquisition-scoped

### Phase H: CLI integration and bounded end-to-end run

Implementer-owned files:

- `src/ntsb_acquire/cli.py`
- `src/ntsb_acquire/runtime.py`

Verifier-owned files:

- `tests/test_cli_smoke.py`
- `tests/test_integration_acquire.py`

Acceptance criteria:

- CLI commands call the implemented services
- `run` completes a bounded acquisition flow against fixtures and mocked HTTP
- downstream contracts are unchanged
- final validation passes:
  - `uv sync --group dev`
  - `uv run pytest`
  - `uv run ruff check .`
  - `uv run mypy src`
  - `uv run ntsb-acquire --help`

## Non-Goals For This Build

- downstream manifest registration
- extracted text artifacts
- OCR
- section parsing
- taxonomy or modeling
- browser automation
