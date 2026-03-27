# Experiments

This folder holds throwaway investigation helpers that should not affect the
production acquisition path.

## CAROL Query Probe

Run:

```bash
uv run python experiments/carol_query_probe.py
```

Outputs:

- summary JSON: `/tmp/carol_probe_results.json`
- raw request payloads: `/tmp/carol_probe/*.payload.json`
- raw response bodies: `/tmp/carol_probe/*.body`

Optional preview:

```bash
for f in /tmp/carol_probe/*.body; do
  echo "===== $f ====="
  head -c 800 "$f"
  echo
  echo
done
```
