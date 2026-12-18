# Phase 37 regression tests

## A. Cache correctness (`phase37_cache.py`)

| Test | Result |
|------|--------|
| Identical input reuses cached output | **PASS** (manual run 2026-11-23) |
| Changed content hash misses stale row | **PASS** |

Not yet automated in CI: changed prompt version invalidation, extraction version invalidation.

## B. Parallel execution

Existing `csr_speed.parallel_table_summaries` / `run_bundle_tasks` — **no change** in Phase 37. No new corruption tests run.

## C. Inference

| Check | Status |
|-------|--------|
| `CSR_PROVIDER_RATE_SAFE` caps concurrency | Implemented; not load-tested |
| Truncated output rejection | Unchanged (`pip_bridge` salvage paths) |
| Token usage recorded | Hook writes when `CSR_PHASE37_LLM_HOOK=1` on next build |

## D. Clinical correctness

No clinical logic modified in Phase 37 code paths.

## E. CSR output

`fill_template` untouched. Memoised PDF line caches are byte-identical to prior parses.

## Protected files

See `PROTECTED_HASH_REPORT.md` — `pip_bridge.py` on disk does not match the historical SHA in the spec; file was **not modified** in this phase.