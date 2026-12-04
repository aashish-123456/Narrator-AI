"""One-shot generator for Phase 37.0 observation artifacts (read-only inputs). Not part of runtime app."""
from __future__ import annotations

import csv
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PE_V2 = ROOT.parent
REPO = PE_V2.parent

TS = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def w(name: str, text: str) -> None:
    (ROOT / name).write_text(text.strip() + "\n", encoding="utf-8")


def load_json(rel: str) -> dict:
    p = PE_V2 / rel
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


content_timing = load_json("csr_tool/_last_build_timing.json")


# --- Part 1 ---
w(
    "APPLICATION_INVENTORY.md",
    f"""# Application inventory (Phase 37.0)

**Generated:** {TS}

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
""",
)

w(
    "APPLICATION_ENTRYPOINTS.md",
    f"""# Application entry points (Phase 37.0)

**Generated:** {TS}

## User-facing

1. **Intake extract** — Upload PDF → `pdf_extractor_ui._extract_batch` → `pip_bridge.extract_pdf`
2. **CSR Step 1** — `pdf_extractor_ui._csr` → `csr_ui_jobs.start_job` → `_content_build_worker`
3. **CSR Step 3** — `pdf_extractor_ui._csr_export` → `run_csr_word_export` → `csr_export.fill_template`
4. **Download** — session `csr_export` bytes + optional `start_pdf_render` background thread

## Developer / CLI

- `python csr_tool/build_reference_csr.py` — full reference path
- `python csr_tool/csr_build_package.py` — content-only package
- `streamlit run protocol_extractor.py` — UI

## CSR build NOT using main path

- `csr_rulebook_build.build_rulebook_csr` — experimental rulebook engine (expander in UI)

## Protected paths (observed constraints from codebase comments)

- `pip_bridge.extract_pdf` / pipeline semantics — treat as protected for redesign
- `csr_export.fill_template` + fixed Word template SHA — protected assembly
""",
)

w(
    "MODULE_DEPENDENCY_MAP.md",
    f"""# Module dependency map (CSR hot path)

**Generated:** {TS}

```mermaid
flowchart TB
  subgraph UI
    PE[protocol_extractor.py]
    UI[pdf_extractor_ui.py]
    JOBS[csr_ui_jobs.py]
  end
  subgraph Content
    SPD[csr_speed.py]
    BLD[csr_builder / csr_synopsis]
    ASM[csr_assembly]
    FIG[csr_figures]
    TIM[csr_build_timing.py]
  end
  subgraph Export
    EXP[csr_composer_export.py]
    FILL[csr_export.fill_template]
    VAL[csr_section_validation]
  end
  subgraph Evidence
    GATE[study_package_gate]
    REG[evidence_registry]
    RTR[evidence_router]
    RSN[csr_reasoning]
  end
  subgraph Extract
    BR[pip_bridge.py]
    PL[pip_api pipeline]
    DB[(pip.db)]
  end
  PE --> UI
  UI --> JOBS
  UI --> BR
  JOBS --> SPD
  JOBS --> BLD --> BR
  JOBS --> ASM --> BR
  JOBS --> FIG --> BR
  UI --> EXP --> GATE
  EXP --> RTR --> RSN
  EXP --> FILL
  FILL --> GATE
  BR --> PL --> DB
```

## Dependency tiers

| Tier | Depends on | Consumers |
|------|------------|-----------|
| 0 | OS, Word COM, Ollama/OpenRouter | `csr_export`, `pip_bridge` |
| 1 | `pip_bridge`, `ExtractionResult` | All CSR modules |
| 2 | `csr_assembly`, `csr_builder` | Step 1 worker, CLI package |
| 3 | `evidence_router`, `study_package_gate` | Step 3 prep, `fill_template` guard |
| 4 | `csr_export` | Step 3 only |

## Circular / lazy imports

- `csr_export` ↔ `csr_assembly` / `csr_builder` (section HTML builders)
- `pdf_extractor_ui` lazy-imports `csr_composer_export` inside `_csr_export`

## Out-of-hot-path modules

`csr_rulebook_*`, `csr_multi_build`, `csr_sections_llm_population` (bulk engine), oncology phase runners.
""",
)

w(
    "DEPENDENCY_REPORT.md",
    f"""# Dependency report (Python / runtime)

**Generated:** {TS}

## Python packages (observed imports)

| Package | Used for |
|---------|----------|
| streamlit | UI |
| sqlalchemy | pip_api DB |
| pywin32 / win32com | Word export |
| pymupdf (fitz) | PDF in export utilities |
| python-dotenv | Env load in CLI |
| concurrent.futures | Parallel LLM / tables |
| httpx/requests (via providers) | Ollama / OpenRouter |
| faiss (optional) | `csr_faiss_retrieval` |
| langextract (optional) | `lx_tables` |

## Repository layout dependency

- `protocol_extractor_v2` adds `pip-platform/apps/api` to `sys.path` (CLI and `pip_bridge`)

## Not present / deferred

- LangGraph, Celery, RQ, Redis (as required deps)
- Neo4j, PyTorch Geometric
- Separate FastAPI CSR service

## Risk

**Tight coupling** of Streamlit session + in-process extraction + Word COM makes horizontal scaling impractical without architectural split (see target architecture).
""",
)

w(
    "CONFIGURATION_INVENTORY.md",
    f"""# Configuration inventory (names only — values not copied)

**Generated:** {TS}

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
""",
)

# --- Part 2 CSR flow ---
w(
    "CSR_EXECUTION_FLOW.md",
    f"""# CSR execution flow (Build CSR end-to-end)

**Generated:** {TS}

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
""",
)

w(
    "RUNTIME_CALL_GRAPH.md",
    f"""# Runtime call graph (CSR)

**Generated:** {TS}

See also: `phase37_performance_optimization/EXECUTION_CALL_GRAPH.md` (aligned).

```
render_pdf_extractor()
  _csr(active_result)
    [live] csr_ui_jobs.render_csr_live_header
    _content_build_worker  ← csr_ui_jobs.start_job
      csr_speed.apply_build_env
      csr_builder.build_csr_title_page → pip_bridge gateway JSON
      csr_synopsis.build_csr_synopsis → ask_json
      csr_assembly.collect_tlf_items
      ThreadPoolExecutor → csr_assembly.summarize_table → csr_llm_json.ask_json
      csr_figures.collect_figures / explain_figures → pip_bridge vision JSON
      csr_assembly.abbreviations_table
    _csr_export(...)
      run_csr_word_export
        prepare_reference_csr_export
          csr_speed.run_bundle_tasks → evidence_router.route_section → csr_reasoning
        csr_export.fill_template
          _fill_once → Word.Application.Documents.Open
          placed.append (sections, TLF HTML inserts)
        csr_section_validation.validate_content_build
```

**Indirect (intake):**

```
_extract_batch → pip_bridge.extract_pdf → pipeline.run_extraction
  → agents.* → LLM via patched LLMGateway.json
```
""",
)

# CSVs Part 2
func_rows = [
    ["order","module","function","stage","llm","external_api","file_io","db","cacheable","blocking","notes"],
    ["1","pdf_extractor_ui","_extract_batch","intake","yes","OpenRouter/Ollama","read PDF","pip.db","yes_hash","yes","Skipped if file_hash COMPLETE"],
    ["2","pip_bridge","extract_pdf","extract","yes","LLM gateway","storage write","yes","yes","yes","18-agent pipeline"],
    ["3","pdf_extractor_ui","_content_build_worker","step1","yes","same","no","no","partial","yes","Background thread"],
    ["4","csr_builder","build_csr_title_page","step1","yes","gateway","no","no","json_cache","yes","~175s in sample"],
    ["5","csr_synopsis","build_csr_synopsis","step1","yes","gateway","no","no","json_cache","yes","Within protocol stage"],
    ["6","csr_assembly","collect_tlf_items","step1","no","no","no","no","session","yes","Deterministic"],
    ["7","csr_assembly","summarize_table","step1","yes","gateway","no","no","session+json","parallel","Per table"],
    ["8","csr_figures","explain_figures","step1","yes","vision","no","no","session","parallel","CSR_FIGURE_WORKERS"],
    ["9","csr_composer_export","run_csr_word_export","step3","optional","reasoning","read template","no","no","yes","Single job queue"],
    ["10","evidence_router","route_section","step3","optional","Ollama chat","no","no","module_cache","partial","3 bundle workers"],
    ["11","csr_export","fill_template","step3","optional","Word COM","temp html","no","no","yes","Dominates wall clock"],
    ["12","csr_export","start_pdf_render","step3","no","Word","docx","no","no","async","Daemon thread"],
]

with (ROOT / "FUNCTION_EXECUTION_INVENTORY.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(func_rows)

dup_rows = [
    ["process","locations","trigger","reuse_exists","severity","evidence"],
    ["Full PDF extract","intake + CLI extract_package","new upload or force=True","SHA-256 pip.db row","high","pip_bridge.extract_pdf"],
    ["Protocol LLM population","Step 1 every build","csr_content_built cleared","session partial only","medium","_last_build_timing protocol 175s"],
    ["All table summaries","Step 1","SUMMARY_VERSION bump or cache miss","csr_tlf_summaries","medium","summarize_table per item"],
    ["study_package_gate","intake, fill_template, export prep","each export","session cache partial","low","grep assess_package"],
    ["Word full assembly","each Build CSR","no incremental fill","none","high","NOT_MEASURED word stage"],
    ["Evidence router","export prep","each export unless cached gen","evidence_router._CACHE","medium","route_section"],
    ["Vision table re-read","csr_assembly borderless","per collect if not cached","json_cache","medium","tlf_builder"],
    ["Abbreviation LLM fill","Step 1","each build","partial","low","_abbr_ai_fill_map"],
]

with (ROOT / "DUPLICATE_PROCESSING_REPORT.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(dup_rows)

llm_loc = [
    ["module","function","build_phase","provider","calls_per_build","cached","duplicate_risk"],
    ["pip_bridge","gateway JSON","intake_extract","configurable","pages*agents","json_cache","re-extract"],
    ["csr_builder","_ask_model / section LLMs","step1","gateway","~10-30","yes","overlap synopsis"],
    ["csr_synopsis","_enrich_llm","step1","gateway","1-5","yes","synopsis overlap"],
    ["csr_assembly","summarize_table","step1","gateway","N tables","yes+session","largest batch"],
    ["csr_figures","explain_figure","step1","vision+text","N figures","yes","—"],
    ["csr_reasoning","route_evidence","step3","local Ollama","≤3 sections","module cache","vs deterministic router"],
    ["csr_rag_pipeline","GemmaClient","step3 optional","Ollama","NOT_MEASURED","embed cache","optional path"],
    ["lx_tables","refine_rows","step1/assembly","LangExtract","per dense table","lx cache","after vision"],
    ["csr_claude_review","review_against","export optional","Anthropic","sections","review_qc off cache","extra pass"],
]

with (ROOT / "LLM_CALL_LOCATION_REPORT.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(llm_loc)

# --- Part 3 Document processing ---
w(
    "DOCUMENT_PROCESSING_AUDIT.md",
    f"""# Document processing audit

**Generated:** {TS}

## Pipeline summary

Upload → `csr_upload_service` (hash, preflight) → `pip_bridge.extract_pdf` → `pipeline.run_extraction` → `ExtractionResult` → CSR modules read regions (no re-PDF-parse in hot path).

## Answers (code-based)

| Question | Finding |
|----------|---------|
| Unchanged doc re-extracted? | **No** if `file_hash` row COMPLETE and `force=False` |
| OCR on native pages? | **v2 gate** `_scanned_page_only_json` limits full-page VLM OCR to scanned/table paths |
| Vision when OCR suffices? | Table intelligence may still call vision for borderless/low-confidence tables |
| Same page multiple models? | Possible: OCR consensus + table vision + (CSR build) figure explain on crops |
| Tables re-extracted? | Pipeline once; CSR may re-read crops via `tlf_builder` / `lx_tables` |
| Results persisted? | **Yes** — `pip.db` + object store + export artifacts |
| Intermediate reuse? | JSON cache, session caches; optional phase37 sqlite |
| Classification sequential? | Pipeline DAG is stage-ordered; page parallelism internal to agents varies |
| Page parallel safe? | Partially in agents; extract job is one document flow |
| Resource limits? | Env timeouts/retries; 60-page CAD test timed out at 803s (**measured**, incomplete) |

## Cost drivers

1. Scanned/hybrid page count → OCRConsensus LLM
2. Table region count → TableIntelligence vision escalations
3. `force=True` or corrupt row → full pipeline replay
""",
)

ext_rows = [
    ["stage","module","typical_duration","measured","source"],
    ["upload_preflight","csr_upload_service","seconds","NOT_MEASURED","—"],
    ["extract_pdf_total","pip_bridge/pipeline","minutes-large PDF","803832ms partial","EXTRACTION_TIMING_REPORT cad_protocol stopped"],
    ["classify","agents/classify","per-page","NOT_MEASURED","—"],
    ["ocr_consensus","agents/textable","per scanned page","NOT_MEASURED","gated in v2"],
    ["table_intelligence","agents/textable","per table region","NOT_MEASURED","—"],
    ["collect_result","pip_bridge._collect","seconds","NOT_MEASURED","—"],
    ["csr_collect_tlf","csr_assembly","seconds-minutes","NOT_MEASURED","—"],
]
with (ROOT / "EXTRACTION_STAGE_TIMINGS.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(ext_rows)

ocr_rows = [
    ["mechanism","module","trigger","cached","notes"],
    ["Tesseract","OCRConsensus","scanned pages","no","optional binary"],
    ["VLM page OCR","textable + pip_bridge gate","scanned/hybrid","json_cache","v2 suppresses native-page junk calls"],
    ["Table vision","TableIntelligence","low confidence tables","json_cache","multi DPI retry"],
    ["TLF crop vision","tlf_builder","CSR assembly","json_cache","not intake"],
]
with (ROOT / "OCR_EXECUTION_REPORT.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(ocr_rows)

tf_rows = [
    ["path","module","output","repeated_in_csr_build"],
    ["Ruled tables","pdfplumber/TableIntelligence","TableArtifact","read from ExtractionResult"],
    ["Borderless","_structural_table_pass","vision HTML","may re-vision"],
    ["Table Sn","csr_assembly.extract_sn_tables","markdown+summary","parallel vision"],
    ["LangExtract refine","lx_tables","row cells","cached per text hash"],
    ["Figures","visual.py + csr_figures","png + narrative","explain_figures LLM"],
]
with (ROOT / "TABLE_FIGURE_EXTRACTION_REPORT.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(tf_rows)

# --- Part 4 Agents ---
w(
    "AGENT_ARCHITECTURE_AUDIT.md",
    f"""# Agent and LLM architecture audit

**Generated:** {TS}

## Two layers

1. **Extraction agents** (pip_api) — layout, OCR, tables, figures, structure; triggered once per `extract_pdf`.
2. **CSR population agents** (functions, not separate processes) — title/synopsis, table summaries, figure narratives, evidence router, optional RAG.

## Provider topology

- **Primary JSON path:** `pip_bridge` → `LLMGateway` (OpenRouter-as-Ollama, Ollama cloud/local, Anthropic, hybrid).
- **Secondary:** `csr_reasoning.GPTOSSClient` — direct `/api/chat` to local Ollama (`CSR_REASONING_MODEL`).
- **Tertiary:** `csr_rulebook_llm` — local `/api/generate` only (experimental).
- **Embeddings:** `csr_faiss_retrieval.embed` — Ollama `nomic-embed-text` with in-memory cache.

## Client instantiation

- Single gateway patch at `pip_bridge` import; **not** per-agent HTTP clients for main JSON.
- Reasoning client separate instance with own cache.

## Silent failure modes (observed patterns)

- `summarize_table` / workers: empty summary cached only if non-blank; blank triggers serial retry (UI).
- JSON salvage / retries in `pip_bridge._json_with_retry`.
- Router: bundle empty may fall back to deterministic routing (code comments in `csr_export`).

## Dead / unused outputs

- Rulebook engine path not default.
- Bulk `csr_sections_llm_population` not on main Composer button path.
""",
)

agent_matrix = [
    ["agent_or_role","module","trigger","model","reuse","duplicates"],
    ["DocumentClassifier","pip_api/agents/classify","extract","NOT_MEASURED","db","—"],
    ["OCRConsensus","pip_api/agents/textable","scanned pages","vision model","json_cache","TableIntelligence same page"],
    ["TableIntelligence","pip_api/agents/textable","TABLE regions","vision","json_cache","lx_tables later"],
    ["TLF summarizer","csr_assembly.summarize_table","step1","OPENROUTER_MODEL","session+json","none"],
    ["Figure explainer","csr_figures.explain_figure","step1","vision","session","none"],
    ["Evidence router","evidence_router.route_section","step3","CSR_REASONING_MODEL","_CACHE","deterministic pre-filter"],
    ["Claude QC","csr_claude_review","optional export","CSR_REVIEW_MODEL","no cache if review","summarize_table QA"],
]
with (ROOT / "AGENT_EXECUTION_MATRIX.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(agent_matrix)

# Copy token sample if exists
tok_audit = [["build_id","model","provider","input_tokens","output_tokens","measured","note"]]
p37 = PE_V2 / "phase37_performance_optimization/TOKEN_CONSUMPTION.csv"
if p37.is_file():
    for row in csv.DictReader(p37.read_text(encoding="utf-8").splitlines()):
        tok_audit.append([row.get("build_id",""), row.get("model",""), row.get("provider",""),
                          row.get("input_tokens",""), row.get("output_tokens",""), row.get("measured","1"),
                          "partial hook sample not full build"])
tok_audit.append(["FULL_E2E","—","—","NOT_MEASURED","NOT_MEASURED","0","Word+intake not in hook sample"])
with (ROOT / "TOKEN_CONSUMPTION_AUDIT.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(tok_audit)

with (ROOT / "LLM_REQUEST_AUDIT.csv").open("w", newline="", encoding="utf-8") as f:
    wcsv = csv.writer(f)
    wcsv.writerow(["request_class","count_per_build","input_tokens","output_tokens","latency","measured"])
    wcsv.writerow(["table_summary", "N_tables", "NOT_MEASURED", "NOT_MEASURED", "~25s stage", "yes stage only"])
    wcsv.writerow(["protocol_synopsis", "1-10", "NOT_MEASURED", "NOT_MEASURED", "175s", "yes"])
    wcsv.writerow(["intake_vision_ocr", "pages*regions", "NOT_MEASURED", "NOT_MEASURED", "NOT_MEASURED", "no"])

w("PROMPT_DUPLICATION_REPORT.md", f"""# Prompt duplication report

**Generated:** {TS}

## Repeated system patterns

- Clinical JSON schema instructions repeated across `csr_builder`, `csr_synopsis`, `csr_assembly.summarize_table`, `csr_figures` (separate modules, separate prompt strings).
- **Hybrid** path may duplicate escalation instructions in `pip_bridge`.
- Reasoning router uses distinct prompt set in `csr_reasoning` — overlaps conceptually with `evidence_router` heuristics.

## Full-document context risk

- `summarize_table` sends table markdown + glossary (not full PDF) — **appropriate**.
- Synopsis enrichment may pull large protocol+SAP text windows — **moderate token risk**.
- Intake vision sends **page images** — high token per scanned page.

## Consolidation opportunity (assessment only)

- Central prompt registry + shared clinical guardrails (POPULATED, no fabricated numerics) — see roadmap P2.
""")

w("MODEL_ROUTING_REPORT.md", f"""# Model routing report

**Generated:** {TS}

| Traffic | Router | Default model (env) |
|---------|--------|---------------------|
| CSR JSON text | `csr_llm_routing` + `pip_bridge` | `OPENROUTER_MODEL` / Ollama tags |
| Vision / tables | gateway patch | same or hybrid → Claude |
| Reasoning bundles | `csr_reasoning` | `CSR_REASONING_MODEL` (local) |
| Embeddings | `csr_faiss_retrieval` | `OLLAMA_EMBED_MODEL` |
| Rulebook | `csr_rulebook_llm` | `CSR_ASSEMBLY_MODEL` local only |

**Inconsistency:** Reasoning and rulebook bypass OpenRouter even when CSR uses hosted provider — can cause "works in synopsis, fails in router" split-brain if local Ollama offline.
""")

# --- Part 5 Evidence ---
for fname, body in [
    ("EVIDENCE_ENGINE_AUDIT.md", f"""# Evidence engine audit\n\n**Generated:** {TS}\n\n## Components\n\n- `evidence_registry.build_registry` — flattens ExtractionResult (read-only).\n- `evidence_store.EvidenceStore` — SQLite optional CSR cache keyed by package hash.\n- `csr_post_extraction` — normalize + retrieve; `PIPELINE_VERSION` stamp.\n- `csr_faiss_retrieval` — optional FAISS + Ollama embed.\n- `study_package_gate` — identity + FOREIGN quarantine.\n- `evidence_router` — LLM bundle selection atop deterministic candidates.\n\n## Recalculation\n\n| Asset | On each build? |\n|-------|----------------|\n| Embeddings | If RAG path enabled; else skipped |\n| Registry | Rebuilt from session results |\n| Router cache | Keyed by generation id — survives within session |\n| evidence_store | Invalidates on template/prompt version in cache_key |\n"""),
    ("EMBEDDING_AND_RETRIEVAL_AUDIT.md", f"""# Embedding and retrieval audit\n\n**Generated:** {TS}\n\n- Embeddings: Ollama HTTP; `_EMBED_CACHE` per model+text SHA1.\n- FAISS index built per retrieval session when enabled — **not** persisted globally in hot path.\n- Duplicate text: cache prevents re-embed for identical strings.\n- Multiple agents searching same evidence: RAG bridge + router + deterministic `csr_assembly` routing — **overlap risk** when RAG toggle on.\n"""),
    ("CSR_MAPPING_AUDIT.md", f"""# CSR mapping audit\n\n**Generated:** {TS}\n\n## Section placement\n\n- Deterministic: `csr_assembly.*_tlf_routing`, heading index in `csr_export`.\n- Router bundles: override when non-empty `selected_tables`.\n- §9.5.3: `csr_section95_model` links variables to figures.\n\n## Risks\n\n- Cross-study: `study_package_gate` FOREIGN blocks export.\n- Amendment version: multi-protocol session uses active `doc` query param — operator must select correct version.\n- Conflicting values: not auto-merged; some sections use first-wins heuristics (**review required**).\n"""),
    ("KNOWLEDGE_GRAPH_READINESS.md", f"""# Knowledge graph readiness\n\n**Generated:** {TS}\n\n**Current:** Relational evidence store + in-memory registry; no Neo4j/NetworkX persistence in production path.\n\n| Technology | Fit | Recommendation |\n|------------|-----|----------------|\n| NetworkX in-memory | Prototype relationships claim→source→section | **Later** (P3) |\n| SQLite graph tables | Audit trail, provenance edges | **Later** (P2) |\n| Neo4j | Multi-study enterprise | **Not now** — ops cost |\n| PyTorch Geometric GNN | — | **Not now** — no training data claim |\n\nA clinical evidence graph would help **traceability** and **duplicate table detection** once TLF placement parity is fixed (see correctness audit).\n"""),
]:
    w(fname, body)

# --- Part 6 Correctness ---
w("CSR_CORRECTNESS_AUDIT.md", f"""# CSR correctness audit

**Generated:** {TS}

## Reference artifact evidence

`phase_csr_completeness/PHASE_FINAL_REPORT.md` (2026-11-19):

- Output DOCX **134 KB**, **9 Word tables**, many TLF rows **NOT_EMBEDDED** in `TABLE_FIGURE_REGISTRY.csv`.
- Phase 5 assembly **PARTIAL**; clinical acceptance **BLOCKED** on reviewer gate.

## Failure origin hypotheses (attributed)

| Symptom | Earliest stage | Downstream |
|---------|----------------|------------|
| Missing §11–§12 tables | Word `fill_template` routing / gated TLF set | Thin results sections |
| Thin §9.3 eligibility | Protocol extraction or LLM truncate | Wrong CSR narrative |
| SAP methods as results | Mapping/prompt guard | Regulatory critical — deterministic checks needed |
| Foreign study tables | `study_package_gate` or gate bypass | Wrong numerics |

## Safeguard checklist (code intent vs observed)

| Rule | Status |
|------|--------|
| Distinct analysis populations | Modeled in prompts; **verify per build** |
| Denominators in tables | Depends on TLF markdown fidelity |
| Missing AE → zero claims | Review required; not fully automated |
| Provenance per claim | Partial — summaries lack universal cite anchor |
| Planned vs observed | Synopsis guards; **not exhaustive** |

See `CSR_DEFECT_ATTRIBUTION.csv` and copied integrity CSVs.
""")

def_rows = [
    ["defect_id","symptom","earliest_stage","modules","downstream","severity"],
    ["D1","TLF NOT_EMBEDDED","word_assembly","csr_export.fill_template","empty §10-§12","P0"],
    ["D2","Only 9 w:tbl in reference DOCX","word_assembly","csr_export","incomplete CSR","P0"],
    ["D3","OpenRouter 402 / LLM fail","inference","pip_bridge","empty summaries","P0"],
    ["D4","Word COM RPC fail","word_assembly","csr_export","no new docx","P0"],
    ["D5","Eligibility gaps","extraction+step1","csr_builder","§9.3 thin","P1"],
]
with (ROOT / "CSR_DEFECT_ATTRIBUTION.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(def_rows)

# Copy subset from phase_csr completeness
src_tf = PE_V2 / "phase_csr_completeness/TABLE_FIGURE_REGISTRY.csv"
if src_tf.is_file():
    shutil.copy(src_tf, ROOT / "TABLE_FIGURE_INTEGRITY_REPORT.csv")
else:
    w("TABLE_FIGURE_INTEGRITY_REPORT.csv", "status,NOT_AVAILABLE\n")

with (ROOT / "SECTION_MAPPING_QUALITY_REPORT.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows([
        ["section","mapping_source","quality","measured"],
        ["9.1-9.3","csr_builder+export","PARTIAL","phase_csr completeness"],
        ["10.x","tlf routing","NOT_EMBEDDED tables","registry csv"],
        ["11.5","bundle+deterministic","NOT_EMBEDDED","registry csv"],
        ["12.x","ae_tlf_routing","NOT_EMBEDDED","registry csv"],
        ["14","csr_figures","PARTIAL","registry csv"],
    ])

with (ROOT / "EVIDENCE_TRACEABILITY_REPORT.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows([
        ["artifact","provenance_stored","survives_to_docx","gap"],
        ["ExtractionResult regions","pip.db","via assembly html","no universal footnote link"],
        ["Table summary LLM","session cache","in table html","no model cite"],
        ["Router bundle","session","selected keys only","audit partial"],
        ["Manual fill fields","session","yes","operator attributable"],
    ])

# --- Part 7 Performance ---
total_s = content_timing.get("total_s", "NOT_MEASURED")
w("PERFORMANCE_BASELINE.md", f"""# Performance baseline

**Generated:** {TS}

## Measured — Step 1 content only

Source: `csr_tool/_last_build_timing.json`

| Stage | Delta (s) | Cumulative (s) |
|-------|-----------|----------------|
| protocol_title_synopsis | 175.2 | 175.2 |
| tlf_summaries | 25.4 | 200.6 |
| figures_sap_95_abbr | 94.2 | 294.8 |
| content_done | 9.2 | **{total_s}** |

**NOT_MEASURED in same artifact:** Word `fill_template`, intake `extract_pdf`, end-to-end wall clock from button to PDF.

## Estimated full user build (~1 hour) — **estimate, not benchmark**

Composition: intake extract (0–40+ min if uncached large PDF) + Step 1 (~5 min measured sample) + Step 3 Word (commonly **15–40 min** per UI copy and ops notes) + optional router/RAG.

## Extraction sample

60-page CAD PDF: **803.8s until stopped**, incomplete (`EXTRACTION_TIMING_REPORT.json`).

## Memory

`phase37_performance_optimization/MEMORY_PROFILE.csv` — sample ~430–560 MB during Step 1 (build 743471f933e348c0).
""")

# STAGE_TIMINGS for phase 7
stage_copy = PE_V2 / "phase37_performance_optimization/STAGE_TIMINGS.csv"
if stage_copy.is_file():
    shutil.copy(stage_copy, ROOT / "STAGE_TIMINGS.csv")
else:
    (ROOT / "STAGE_TIMINGS.csv").write_text("status,NOT_MEASURED\n", encoding="utf-8")

mem_copy = PE_V2 / "phase37_performance_optimization/MEMORY_PROFILE.csv"
if mem_copy.is_file():
    shutil.copy(mem_copy, ROOT / "RESOURCE_UTILIZATION.csv")
else:
    (ROOT / "RESOURCE_UTILIZATION.csv").write_text("status,NOT_MEASURED\n", encoding="utf-8")

w("CRITICAL_PATH_ANALYSIS.md", f"""# Critical path analysis

**Generated:** {TS}

## Serial bottlenecks

1. **csr_ui_jobs** — one background worker; content and export do not overlap.
2. **Word COM `fill_template`** — single-threaded inserts; dominant Step 3 time (**NOT_MEASURED** numeric).
3. **Protocol synopsis LLM block** — 175s measured before parallel TLF work begins.
4. **extract_pdf** — when uncached, blocks intake before any CSR step.

## Parallelized (safe within step)

- Table summaries (`CSR_TABLE_WORKERS`)
- Figure explanations (`CSR_FIGURE_WORKERS`)
- Bundle tasks (max 3) — still after prep

## Must remain sequential

- Pipeline agent DAG per document (repair pass excepted)
- Step 1 ordering: protocol before TLF model context (current worker)
- Word open → section walk → save
""")

w("TOKEN_WASTE_ANALYSIS.md", f"""# Token waste analysis

**Generated:** {TS}

## High-impact waste vectors (assessment)

| Vector | Mechanism | Mitigation class |
|--------|-----------|------------------|
| Re-extract + vision | `force=True` or cache miss | Content-addressed extract cache (exists: hash) |
| Per-table fresh summary | Full Step 1 rebuild | Incremental planner + session cache (partial exists) |
| Scanned misclassification | Short text → scanned → VLM OCR | Page profiler tuning / hybrid rules |
| Duplicate JSON prompts | Independent modules | Central gateway + prompt registry |
| Claude review on all | `CSR_CLAUDE_REVIEW=1` | Targeted QC only |
| Reasoning router + heuristics | Both run | Single decision layer |

**Measured token rows:** see `TOKEN_CONSUMPTION_AUDIT.csv` (partial sample only).

**NOT_MEASURED:** Total tokens per full E2E CSR on PHA022121 package.
""")

# --- Part 8 Technology ---
w("TECHNOLOGY_ASSESSMENT.md", f"""# Technology assessment (no installs performed)

**Generated:** {TS}

## Workflow orchestration

| Option | Verdict |
|--------|---------|
| Current (functions + ThreadPoolExecutor + csr_ui_jobs) | **Retain** short term |
| asyncio / existing pip_bridge loop | **Retain** for LLM fan-out |
| LangGraph | **Later** — checkpoint/resume across restarts |
| Celery/RQ | **Later** — if Word/export moved to worker service |

## Extraction

| Tool | Role today | Note |
|------|------------|------|
| pip pipeline | Primary | Protected |
| PyMuPDF | Export utilities | Keep |
| pdfplumber | Ruled tables in pipeline | Keep |
| Docling/Tesseract/Paddle | Partial (tesseract optional) | Evaluate on scanned cohort **later** |

## Caching

SQLite (`pip.db`, json cache, evidence_store, phase37 cache) — **extend** content-addressed CSR stage cache.

## Retrieval

FAISS + nomic embed optional; knowledge graph **later**.

## Validation

Pydantic in contracts modules; `csr_section_validation` post-export — strengthen claim-level rules (P0).

## Observability

`csr_build_timing`, Phase37 hook optional, Streamlit live log — **expand** unified trace id (Phase A roadmap).
""")

with (ROOT / "TECHNOLOGY_DECISION_MATRIX.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows([
        ["technology","problem","perf","correctness","complexity","recommendation"],
        ["Content-addressed cache","repeated LLM","high","neutral","medium","now (P1)"],
        ["Central inference gateway","split providers","medium","high","high","later (P2)"],
        ["LangGraph checkpoints","resume Word fail","medium","neutral","high","later (P3)"],
        ["Redis","distributed queue","high","neutral","medium","not now"],
        ["Neo4j graph","provenance","low","high","high","not now"],
        ["OpenTelemetry","trace E2E","medium","medium","medium","P1 instrumentation"],
    ])

# --- Part 9 Architecture ---
w("CURRENT_VS_TARGET_ARCHITECTURE.md", f"""# Current vs target architecture

**Generated:** {TS}

## Current

Streamlit UI → session state → parallel LLM pools → monolithic Word fill; extraction in pip.db; optional RAG/router.

## Target (assessment)

- **Retain:** pip_bridge extract, fill_template, study_package_gate, csr_assembly routing, evidence_registry.
- **Improve:** incremental build planner, unified telemetry, TLF placement parity tests.
- **Combine:** LLM JSON + reasoning into **one gateway** with policy (not two HTTP stacks).
- **Remove:** nothing mandatory without parity proof; deprecate fast-build skip in production.
- **Add:** execution controller, content-addressed stage cache, resumable Word sub-phases (export only).

See `TARGET_EXECUTION_GRAPH.md` and `PROPOSED_MODULE_CHANGES.csv`.
""")

w("TARGET_EXECUTION_GRAPH.md", f"""# Target execution graph (proposed)

**Generated:** {TS}

```
Planner (incremental) → Extract cache lookup
  → Stage cache (protocol, per-table, per-figure keys)
  → Parallel worker pool (rate-aware gateway)
  → Validation gates (deterministic clinical rules)
  → Word render single flight (checkpoint optional)
  → PDF async
```

Failure: fail stage → retry stage → do not rerun extract if inputs unchanged.
""")

with (ROOT / "PROPOSED_MODULE_CHANGES.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows([
        ["module","action","priority","risk"],
        ["csr_ui_jobs","extend: job types / queue","P2","low"],
        ["phase37_incremental","wire planner UI preview","P1","medium"],
        ["pip_bridge","instrument only","P1","high protected"],
        ["csr_export","TLF placement tests not rewrite","P0","high protected"],
        ["csr_reasoning","merge into gateway policy","P2","medium"],
        ["csr_rag_bridge","default off until parity","P2","low"],
    ])

# --- Part 10 Roadmap ---
w("IMPLEMENTATION_ROADMAP.md", f"""# Implementation roadmap (authorization required)

**Generated:** {TS}

**No optimizations implemented in Phase 37.0.**

## P0 — Correctness / reliability

| Item | Problem | Evidence | Change | Risk |
|------|---------|----------|--------|------|
| TLF Word placement | NOT_EMBEDDED registry | `TABLE_FIGURE_INTEGRITY_REPORT.csv` | Diagnose `fill_template` routing vs collected items | High — protected file |
| LLM failure visibility | Empty previews / 402 | ops logs | Hard-fail Step 1 on zero TLF | Low |
| Word COM hygiene | RPC hang | `_sla30_build.log` | Dedicated Word instance + timeout/retry policy | Medium |

## P1 — Performance (measured opportunities)

| Item | Evidence | Expected benefit |
|------|----------|----------------|
| Instrument E2E | NOT_MEASURED Word stage | Baseline for claims |
| JSON cache warm | existing `var-v2/json_response_cache` | **Estimated** large on rebuild |
| Skip redundant gate | duplicate assess | Small CPU |
| Increase parallel tables | 25s TLF stage measured | **Measured** stage already efficient vs protocol 175s |

## P2 — Architecture

Central inference gateway; incremental Step 1; SQLite stage cache (extend phase37_cache pattern).

## P3 — Advanced

LangGraph resume; NetworkX provenance; optional worker service for Word.

## Phases A–G (from spec)

- **A:** Instrumentation + E2E timings + token ledger
- **B:** Caching + incremental planner
- **C:** Resource-aware workers (already partial in csr_speed)
- **D:** Gateway + token optimization
- **E:** Evidence mapping correctness
- **F:** Incremental Word assembly
- **G:** Graph + distributed execution
""")

# --- Executive summary ---
w("EXECUTIVE_SUMMARY.md", f"""# Executive summary — Phase 37.0 application observation

**Generated:** {TS}  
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
""")

print("Phase 37.0 artifacts complete:", ROOT)