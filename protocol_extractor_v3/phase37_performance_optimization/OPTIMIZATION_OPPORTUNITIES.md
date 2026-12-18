# Optimization opportunities (ranked)

## Measured sample (one Streamlit content build)

From `csr_tool/_last_build_timing.json` (measured, not estimated):

| Stage | Δ (s) |
|-------|-------|
| protocol_title_synopsis | 272.6 |
| tlf_summaries | 19.4 |
| figures_sap_95_abbr | 75.1 |
| content_done (tail) | 7.4 |
| **Total** | **374.5** |

Dominant cost: **§1/§2 protocol LLM population**, then figures/SAP, then TLF summaries (parallel).

## Implemented this phase (short diffs only)

1. **Phase 37 telemetry** — `BuildTimer` writes `builds/<id>/STAGE_TIMINGS.csv` (+ optional LLM hook).
2. **Provider rate guard** — `CSR_PROVIDER_RATE_SAFE=1` caps `CSR_LLM_CONCURRENCY` at 4 (config bottleneck).
3. **Memoised** `_running_lines` / `_repeated_lines` (same pattern as `_dq_body_lines`).
4. **SQLite cache foundation** — `phase37_cache.py` (opt-in; not yet on extraction hot path).
5. **IncrementalBuildPlanner** — preview-only dependency plan (37.3 foundation).

## High leverage (config, no architecture change)

| Lever | Action |
|-------|--------|
| Hosted 429 thrash | Keep `CSR_LLM_CONCURRENCY` ≤ 4–6 on OpenRouter free/shared pool |
| Warm rebuild | `CSR_JSON_CACHE` + disk layer (`CSR_JSON_CACHE_DISK=1`) |
| Draft iteration | `CSR_ALLOW_FAST_BUILD=1` + `CSR_FAST_BUILD` only for previews |
| 16 GB RAM | `CSR_RESOURCE_SAFE=1` for single local 31B inference |

## Medium (future, after cache tests)

- Wire `phase37_cache` into classification / non-LLM lifts (not extraction).
- Incremental planner drives Step 1 skip flags (explicit REUSED_FROM_CACHE only).
- Inference gateway module (single queue) **without** editing `pip_bridge.py` internals.

## Low / blocked

- Parallel Word COM (still `MAX_RENDER_WORKERS=1`).
- Rewrite `fill_template` or template — **forbidden**.