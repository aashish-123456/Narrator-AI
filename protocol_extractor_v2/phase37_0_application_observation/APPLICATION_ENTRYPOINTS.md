# Application entry points (Phase 37.0)

**Generated:** 2026-11-23T05:38:43Z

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
