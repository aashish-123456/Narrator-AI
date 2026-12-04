# Configuration inventory (names only — values not copied)

**Generated:** 2026-11-23T05:38:43Z

Sources: `csr_speed.py`, `pip_bridge.py`, `csr_llm_routing.py`, `csr_reasoning.py`, `run_v2.cmd`, `.env` keys referenced in code (secrets redacted).

## CSR build / parallelism

| Variable | Purpose |
|----------|---------|
| `CSR_FAST_BUILD` / `CSR_ALLOW_FAST_BUILD` | Skip LLM-heavy steps (draft) |
| `CSR_OPTIMIZED_BUILD` / `CSR_HIGH_PARALLEL` | Worker caps |
| `CSR_TABLE_WORKERS` | Parallel `summarize_table` |
| `CSR_FIGURE_WORKERS` | `explain_figures` pool |
| `CSR_BUNDLE_WORKERS` | `run_bundle_tasks` (§9/§12/§11.5) |
| `CSR_LLM_CONCURRENCY` | Align with table workers |
| `CSR_TLF_INSERT_BATCH` | Word HTML batch insert |
| `CSR_EXPORT_PDF` | Sync vs background PDF |

## LLM / providers

| Variable | Purpose |
|----------|---------|
| `CSR_LLM_PROVIDER` | openrouter / anthropic / hybrid |
| `CSR_LLM_ROUTING` | local vs hosted policy |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | Cloud text/vision |
| `OLLAMA_*` | Local/cloud Ollama |
| `CSR_TEXT_MODEL`, `CSR_JSON_CACHE`, `CSR_JSON_CACHE_DISK` | Cache + routing |
| `CSR_REASONING_ENABLED`, `CSR_REASONING_MODEL` | GPT-OSS router (separate HTTP) |
| `CSR_CLAUDE_REVIEW`, `CSR_REVIEW_MODEL` | Post-QC |
| `CSR_HYBRID_VISION` | Escalate vision to Claude |

## Extraction / pip

| Variable | Purpose |
|----------|---------|
| `DATABASE_URL`, `STORAGE_ROOT` | pip v2 isolation |
| `CSR_ISOLATED_PIP_DB` | Per-build SQLite (CLI) |
| `CSR_EXTRACTION_TRACE_PATH` | Optional JSON trace |

## RAG / evidence

| Variable | Purpose |
|----------|---------|
| `CSR_EVIDENCE_DB` | Evidence SQLite path |
| `CSR_RAG_NARRATIVES`, `CSR_POST_EXTRACTION_USE_LLM` | RAG gates |
| `LX_TABLE_REFINE` | LangExtract table pass |

## Phase 37 performance flags (optional module)

| Variable | Purpose |
|----------|---------|
| `CSR_PHASE37`, `CSR_PHASE37_LLM_HOOK` | Telemetry |
| `CSR_PROVIDER_RATE_SAFE`, `CSR_RESOURCE_SAFE` | Concurrency caps |

## UI session keys (non-env)

`csr_content_built`, `csr_tlf_summaries`, `csr_fig_expl`, `csr_content_job_id`, `csr_export_job_id`, `csr_export` (docx bytes).
