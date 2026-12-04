# Technology assessment (no installs performed)

**Generated:** 2026-11-23T05:38:43Z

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
