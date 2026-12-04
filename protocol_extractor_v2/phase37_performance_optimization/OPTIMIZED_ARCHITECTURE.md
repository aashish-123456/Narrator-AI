# Optimized architecture (incremental on existing engine)

## Principle

The **same** CSR pipeline runs by default. Phase 37 adds:

- Observability (`phase37_telemetry`, UI expander)
- Opt-in resource caps (`CSR_RESOURCE_SAFE`)
- Persistent SQLite cache **layer** beside existing `CSR_JSON_CACHE`
- Incremental planner **preview** (no silent skips yet)

## Rollback

Set `CSR_PHASE37=0` to disable telemetry and LLM hook. Remove `CSR_RESOURCE_SAFE`. Original build buttons and CLI unchanged.

## LangGraph (37.4) — not installed

No `langgraph` in project requirements. Orchestration remains Python functions + `csr_ui_jobs` background thread + existing `run_bundle_tasks` parallelism. A future graph can wrap the stages listed in `EXECUTION_CALL_GRAPH.md` without replacing `fill_template`.

## Cloud execution (37.11) — deferred

**Do not** upload clinical PDFs to Cloudflare or other clouds in this phase. Note for future:

- Durable workflows for long Word exports
- Secrets and OIDC at boundary
- Data residency: default **on-prem** (`extract_pdf`, Ollama, local SQLite cache)
- Vendor lock-in vs self-hosted Queue + existing job runner

## MCP (37.10) — optional later

Expose deterministic tools (`get_build_status`, `get_cached_extraction`) only if external agents need them; LangGraph/internal Python should call modules directly.

## Inference

Today: all requests flow through existing `pip_bridge._ORIG_JSON` (with optional runtime audit wrapper). A separate **inference gateway** module may centralize queue/dedup **in front of** that hook in a later sub-phase — not a replacement for clinical routing inside `pip_bridge`.