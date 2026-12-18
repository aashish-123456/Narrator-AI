# CSR execution flow (Build CSR end-to-end)

**Generated:** 2026-11-23T05:38:43Z

## Preconditions

- Intake: Protocol (+ optional SAP, TLF) extracted → `ExtractionResult` in `st.session_state['pip_docs']`
- `study_package_gate.assess_package` may block FOREIGN / UNKNOWN TLF

## Streamlit path (canonical)

| Step | Trigger | Stages | LLM? | Blocks next? |
|------|---------|--------|------|--------------|
| 0 | Open CSR Composer | `apply_build_env`, live job panel | No | — |
| 1 | Build content | `_content_build_worker` | **Yes** (unless fast) | Step 3 expects `csr_content_built` |
| 2 | Preview / edit | UI only | Manual regen buttons may call LLM | — |
| 3 | Build CSR | `run_csr_word_export` | Router/RAG optional | — |
| 4 | Download | bytes from session | PDF poll | — |

### Step 1 detail (serial phases inside one background job)

1. `build_csr_title_page` + `build_csr_synopsis` (LLM)
2. `collect_tlf_items` → parallel `summarize_table` (LLM per uncached table)
3. `collect_figures` → `build_variable_model` → `explain_figures` (LLM)
4. SAP lifts, abbreviations (LLM for undefined abbr)
5. Session snapshot returned to UI thread

**Cache:** `csr_tlf_summaries`, `csr_fig_expl`, `pip_bridge` JSON cache, `SUMMARY_VERSION`

### Step 3 detail

1. `prepare_reference_csr_export` — refresh §5/§6, `run_bundle_tasks` → `evidence_router.route_section` (reasoning LLM if enabled)
2. Optional `csr_rag_bridge.run_pipeline`
3. `fill_template` → `_fill_once`: Word COM walk, `placed.append` per section/table
4. Optional PDF render thread
5. `csr_section_validation.validate_content_build`

## CLI path

`build_reference_csr.main`: `csr_build_package.extract_package` (may re-extract PDFs) → bundles → `fill_template` (no `run_csr_word_export` wrapper).

## Failure / resume

| Stage | Resumable? | Notes |
|-------|------------|-------|
| pip extract | Partial | DB row + hash; `force=True` full rerun |
| Step 1 | No checkpoint | Restart job; caches shorten rerun |
| Word fill | No | Single `_fill_once`; COM retry at `fill_template` level |
| Background job | Poll only | `csr_ui_jobs` does not checkpoint mid-worker |

## Repeated work risks (see DUPLICATE_PROCESSING_REPORT.csv)

- Full Step 1 on every content build (no section-level planner in production UI)
- `fill_template` always full template walk
- `study_package_gate` at export even if assessed at intake
- Re-upload / `force` extract duplicates 18-agent pipeline
