# Target execution graph (proposed)

**Generated:** 2026-11-23T05:38:43Z

```
Planner (incremental) → Extract cache lookup
  → Stage cache (protocol, per-table, per-figure keys)
  → Parallel worker pool (rate-aware gateway)
  → Validation gates (deterministic clinical rules)
  → Word render single flight (checkpoint optional)
  → PDF async
```

Failure: fail stage → retry stage → do not rerun extract if inputs unchanged.
