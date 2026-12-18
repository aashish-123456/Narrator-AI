# Phase 37 — status report

**Strategy:** Keep the working CSR architecture; short improvements at real bottlenecks. Full LangGraph / cloud / MCP **not** implemented.

## Completed in this pass

| Spec section | Status | Notes |
|--------------|--------|-------|
| 37.1 Baseline audit | **Done** | Call graph, measured sample timings, protected hash report |
| 37.2 Persistent cache | **Foundation** | SQLite `phase37_cache.py`; regression tests pass |
| 37.3 Incremental execution | **Foundation** | `IncrementalBuildPlanner` preview only |
| 37.4 LangGraph | **Deferred** | Package absent |
| 37.5–37.8 Workers / gateway | **Partial** | Rate guard + `CSR_RESOURCE_SAFE`; gateway not split yet |
| 37.9 Token optimization | **Documented** | Reuse `CSR_JSON_CACHE`, section cache keys in session |
| 37.10 MCP | **Deferred** | |
| 37.11 Cloud | **Note only** | See `OPTIMIZED_ARCHITECTURE.md` |
| 37.12 Dashboard | **Minimal** | CSR Composer expander + live build log |
| 37.13–37.14 Tests / benchmark | **Partial** | Cache tests run; full 7-scenario benchmark **not** run this session |
| 37.15 Acceptance | **Open** | Needs instrumented cold/warm/protocol-only benchmark runs |

## Environment flags

| Variable | Default | Purpose |
|----------|---------|---------|
| `CSR_PHASE37` | `1` | Stage CSV + build ID |
| `CSR_PHASE37_LLM_HOOK` | `1` | Runtime LLM audit (no file edit to pip_bridge) |
| `CSR_PROVIDER_RATE_SAFE` | `1` | Cap LLM concurrency at `CSR_LLM_CONCURRENCY_CAP` (4) |
| `CSR_RESOURCE_SAFE` | `0` | Conservative worker caps for 16 GB CPU |

## Next steps (recommended order)

1. Run cold + warm CSR build with telemetry; fill `LLM_CALL_AUDIT.csv` from hook.
2. Benchmark cache hit ratio vs `CSR_JSON_CACHE` disk stats.
3. Wire incremental planner to Step 1 with explicit UI preview (no auto-skip).
4. LangGraph only if resumable checkpoints are required across process restarts.

## Clinical / regulatory safeguards

Unchanged: POPULATED, OIDC fail-closed, no fabricated results, `fill_template` and template preserved.