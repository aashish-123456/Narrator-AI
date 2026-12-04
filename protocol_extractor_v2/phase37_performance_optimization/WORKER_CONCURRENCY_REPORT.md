# Worker concurrency report

## Last measured build (`_last_build_timing.json`)

| Env | Value |
|-----|-------|
| CSR_TABLE_WORKERS | 24 |
| CSR_FIGURE_WORKERS | 10 |
| CSR_BUNDLE_WORKERS | 3 |
| CSR_TLF_INSERT_BATCH | 3 |
| CSR_LLM_CONCURRENCY | 24 |

## Phase 37 defaults (new)

With `CSR_PROVIDER_RATE_SAFE=1` (default): `CSR_LLM_CONCURRENCY` reduced to **4** at `apply_build_env` unless already ≤ cap.

With `CSR_RESOURCE_SAFE=1`: maps `MAX_*_WORKERS` to table/LLM caps (see `phase37_workers.py`).

## Word render

Implicit **1** active Word COM export (`csr_ui_jobs` pool max_workers=1).