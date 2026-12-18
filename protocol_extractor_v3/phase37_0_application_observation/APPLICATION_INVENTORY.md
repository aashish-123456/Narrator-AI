# Application inventory (Phase 37.0)

**Generated:** 2026-11-23T05:38:43Z

## Product

**Protocol Intelligence Platform (PIP) v2** — Streamlit clinical document workspace with **CSR Composer** producing ICH E3 Word reports from Protocol / SAP / TLF extractions.

## Entry points (verified in code)

| # | Entry | Path | Role |
|---|--------|------|------|
| 1 | Streamlit shell | `protocol_extractor_v2/protocol_extractor.py` | `st.set_page_config` → `pdf_extractor_ui.render_pdf_extractor()` |
| 2 | Batch launcher | `protocol_extractor_v2/run_v2.cmd` | Sets CSR parallel env vars; starts Streamlit |
| 3 | CLI reference CSR | `protocol_extractor_v2/csr_tool/build_reference_csr.py` | `extract_package` → `csr_export.fill_template` |
| 4 | CLI package extract | `protocol_extractor_v2/csr_tool/csr_build_package.py` | PDF extract + content assembly without Streamlit |
| 5 | Supervisor jobs | `csr_extraction_supervisor.py` / `csr_extraction_job_runner.py` | Subprocess extract with isolated SQLite |
| 6 | Phase / audit scripts | `scripts/*`, `phase_csr_completeness/*` | Offline audits (not user-facing) |

## Frontend

- **Framework:** Streamlit (`pdf_extractor_ui.py`, ~6k LOC)
- **Pages (sidebar nav):** library, intake, studio, tables, review, **csr** (Composer), help
- **Theme:** `pip_theme.py`
- **Background jobs:** `csr_ui_jobs.py` (single-thread pool, max_workers=1)

## Backend (in-process)

- No separate FastAPI server for CSR; **pip_api** runs in-process via `pip_bridge.py`
- **Platform root:** `pip-platform/apps/api/pip_api/` (18-agent extraction pipeline)
- **Persistence:** SQLAlchemy SQLite `var-v2/pip.db` + object store under `pip-platform/var-v2/objects/`

## CSR-specific modules (non-exhaustive)

| Area | Modules |
|------|---------|
| Content population | `csr_builder.py`, `csr_synopsis.py`, `csr_sections_56.py`, `csr_assembly.py`, `csr_figures.py`, `csr_section95_model.py` |
| Evidence & routing | `evidence_router.py`, `evidence_registry.py`, `study_package_gate.py`, `csr_reasoning.py` |
| RAG (optional) | `csr_post_extraction.py`, `csr_faiss_retrieval.py`, `csr_rag_pipeline.py`, `csr_rag_bridge.py` |
| Export | `csr_export.py` (~7k LOC), `csr_composer_export.py`, `csr_content_contracts.py` |
| Build orchestration | `csr_speed.py`, `csr_build_timing.py`, `csr_ui_jobs.py` |
| Validation | `csr_section_validation.py`, `csr_claude_review.py`, `csr_section_integrity.py` |
| LLM gateway | `pip_bridge.py`, `csr_llm_json.py`, `csr_llm_routing.py` |

## Agent architecture (extraction)

Pipeline stages in `pip_api/services/pipeline.py` invoke agents under `pip_api/agents/`:

- `classify.py` — document / page classification
- `layout.py` — regions
- `geometry.py` — geometry helpers
- `textable.py` — native text, OCR consensus, table intelligence
- `visual.py` — figures, captions
- `structure.py` — index / metadata
- `coverage.py` — validation / repair trigger
- `output.py` — markdown/json/zip exports

(Colleague count in product docs: **18 agents** — includes sub-agents within modules above.)

## Database & persistence

| Store | Location | Use |
|-------|----------|-----|
| Extraction catalog | `pip-platform/var-v2/pip.db` | Documents, pages, regions, artifacts |
| CSR evidence DB | `csr_evidence.sqlite` (env `CSR_EVIDENCE_DB`) | Evidence packages |
| LLM JSON cache | `var-v2/json_response_cache/` | Content-addressed LLM responses |
| CLI isolated DBs | `protocol_extractor_v2/var/cli_build_dbs/pip_build_*.db` | Reference builds |
| Streamlit session | `st.session_state` | CSR content snapshot, export bytes |
| Phase37 opt cache | `var/phase37_content_cache.sqlite3` | **Exists from separate Phase 37 perf work** — not required for CSR path |

## External integrations

- **OpenRouter** / **Ollama** (local + cloud) via `pip_bridge` `LLMGateway`
- **Anthropic Claude** (hybrid vision, optional `CSR_CLAUDE_REVIEW`)
- **Microsoft Word** COM (`pywin32`) for DOCX assembly
- **PyMuPDF (fitz)** for PDF utilities in export path
- **Tesseract** (optional) inside `OCRConsensus`
- **LangExtract** (`lx_tables.py`) for table row refinement

## Test infrastructure

- `tests_phase*.py`, `tests_csr_*.py` — acceptance suites
- `phase_csr_completeness/` — section audits vs reference DOCX
- `oncology_phase*_acceptance/` — extraction / routing regression fixtures

## Note on `phase37_performance_optimization/`

A **prior** folder contains partial instrumentation (`phase37_telemetry`, `phase37_cache`). Phase 37.0 observation treats it as **optional hooks**, not wired into all production paths. Findings here do not assume those optimizations are active.
