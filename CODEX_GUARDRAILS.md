# Codex Guardrails

Use this guardrail in prompts that modify this repository:

Mission guardrail:
Keep this work within acquisition and indexing only.
Do not add semantic interpretation, modeling, analytical inference, or taxonomy prediction.
Preserve raw artifacts and deterministic metadata.
Prefer minimal, surgical edits over refactors.

Review gate:
Before making changes, confirm the requested work belongs to:
- acquisition
- indexing
- storage
- lineage
- reproducibility

If the requested work drifts into:
- semantic interpretation
- causal inference
- taxonomy inference
- report-content analysis
- predictive modeling

then stop and call out the scope drift explicitly.
