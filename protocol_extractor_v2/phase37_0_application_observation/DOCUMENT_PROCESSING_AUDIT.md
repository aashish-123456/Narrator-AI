# Document processing audit

**Generated:** 2026-11-23T05:38:43Z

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
