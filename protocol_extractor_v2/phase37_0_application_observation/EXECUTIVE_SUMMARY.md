# Executive summary — Phase 37.0 application observation

**Generated:** 2026-11-23T05:38:43Z  
**Status:** Observation complete — **await authorization** before Phase 37 optimizations.

## 1. Why ~one hour?

**NOT_MEASURED** as a single instrumented E2E on the production PHA022121 package. Decomposition from code + partial timings:

- Uncached **PDF extraction** (18-agent, vision/OCR on hard pages) — **0–40+ min** (803s observed on 60-page stress test, incomplete).
- **Step 1** content — **~5 min** measured (`_last_build_timing.json`, 304s) dominated by **protocol/synopsis LLM (~175s)** then figures (~94s).
- **Step 3 Word** — commonly **15–40 min** (UI/ops guidance); **NOT_MEASURED** in timing JSON.
- Optional **router/RAG/Claude review** add variable LLM.

## 2. Five largest time consumers (evidence-weighted)

1. Word `fill_template` / COM assembly — **critical path, NOT_MEASURED**
2. `pip_bridge.extract_pdf` when uncached — **high on large PDFs**
3. Protocol title + synopsis LLM — **175s measured**
4. Figure narratives + §9.5 model + SAP/abbr block — **~94s measured**
5. TLF table summaries — **25s measured** (parallelized)

## 3. Five largest token consumers (inferred from architecture)

1. Intake vision/OCR/table intelligence (per page/region)
2. `summarize_table` × N tables
3. `build_csr_synopsis` / title page JSON calls
4. `explain_figure` vision + text
5. Optional `CSR_CLAUDE_REVIEW` + reasoning router

**Partial sample:** `TOKEN_CONSUMPTION_AUDIT.csv` (hook subset, not full build).

## 4. Unnecessarily repeated tasks

- Full Step 1 on each content build (no production incremental planner)
- Full Word template walk each export
- CSR rebuild re-runs router unless cache hits
- `force=True` or version bump re-extracts entire PDF
- Optional duplicate package assessment at export

## 5. Safe parallelization

- Table summaries, figure explains, bundle workers (3), LLM JSON via `run_many`/`ThreadPoolExecutor`
- Multiple **documents** in intake batch (separate extract jobs) — with rate limits

## 6. Must stay sequential

- Word COM document mutation
- Current Step 1 worker ordering (protocol → TLF → figures)
- Pipeline stage DAG (per document)
- `csr_ui_jobs` single worker (content vs export queued)

## 7. Incorrect / incomplete CSR causes

- **Assembly:** TLF collected but **NOT_EMBEDDED** in reference DOCX (phase_csr registry)
- **Inference failures:** OpenRouter credits / empty summaries
- **Extraction/classification:** eligibility and table text quality
- **Mapping:** router vs deterministic disagreements
- **Word failures:** COM RPC aborts entire export

## 8. Retain

`pip_bridge.extract_pdf` pipeline, `csr_export.fill_template`, `study_package_gate`, `csr_assembly` collectors/routers, `csr_composer_export` prep, Streamlit job wrapper, JSON response cache.

## 9. Introduce (recommended order)

Instrumentation (E2E), stage content cache, incremental planner UI, central inference policy, claim-level validation, optional graph provenance (**later**).

## 10. Safest implementation order

**A** Instrument → **P0** TLF placement & LLM fail-closed → **B** cache/incremental → **C** workers (tune existing env) → **D** gateway/tokens → **E** mapping correctness → **F** incremental Word → **G** graph/distributed.

---

**Acceptance (Part 11):** No protected files, templates, production config, or clinical review state were modified during this phase. All artifacts under `phase37_0_application_observation/`.
