# Mission

## Objective

Build a reproducible acquisition and indexing layer for real-world pipeline incident evidence from NTSB systems.

The system should preserve raw source artifacts in their original form while creating a deterministic, traceable metadata layer that makes the corpus usable for downstream analytics, search, and AI workflows.

## Focus

- Accurate and repeatable data retrieval
- Clear query definition and scope control
- Preservation of raw structure and content
- Deterministic identifiers and lineage
- Docket/document indexing sufficient to make the corpus usable
- Immutable storage and rerun-safe current state

## In Scope

- CAROL investigation discovery
- Public docket page retrieval
- Raw artifact preservation (JSON, HTML, downloaded source files)
- Deterministic metadata extraction needed to index the corpus
- SQLite current-state tracking
- Append-only manifests
- Content-addressed blob storage
- Copy/materialization mechanisms for downstream use

## Out of Scope

- Semantic interpretation of incident causes
- Taxonomy inference beyond deterministic indexing fields
- Analytical modeling or insight generation
- LLM-derived conclusions
- Probabilistic or predictive risk analysis
- Full downstream extraction/structuring of report contents

## Success Criteria

- Investigations can be consistently retrieved using defined queries
- Docket indexes can be consistently retrieved from public docket pages
- Raw source artifacts are preserved in original form
- Downloaded documents are stored immutably and deduplicated
- Deterministic identifiers, manifests, and current-state tables provide lineage and rerun safety
- The corpus is queryable and materializable for downstream workflows
- No semantic interpretation or analytical modeling is introduced at this stage
