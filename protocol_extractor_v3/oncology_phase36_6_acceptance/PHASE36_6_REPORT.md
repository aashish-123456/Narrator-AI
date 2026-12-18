# Phase 36.6 document-review recovery and extraction reliability

Phase status: **PARTIAL**.

This run is not clinical validation or production readiness.

| Layer | Status |
|---|---|
| Software tests | 30 focused tests passed, 0 failed |
| Browser review-route | PASS for the loaded synthetic CARD protocol after session hydration |
| Fresh extraction execution | NOT_COMPLETED |
| Extraction correctness | NOT_COMPLETED |
| Review-ledger and authorization | PASS for fail-closed fixture tests |
| Rendered-document quality | INSPECTED in the UI; no new CSR generated |
| OIDC | BLOCKED |
| Clinical-review | NOT_VERIFIED |
| Production-security | BLOCKED |

## What was verified

The isolated app at `http://127.0.0.1:8767` opened the saved `cardiology_protocol_v1.pdf` study. Studio showed `SYN-P36-CARD-1001`. Review rendered `Loaded document review`. That protocol has no `Section:` labels, so the review page correctly said there were no section-labelled source statements. Authenticated acceptance stayed `BLOCKED_NOT_CONFIGURED`. `POPULATED` remains 0.

The mixed set requested for pipeline testing was copied into `sources/` and inspected:

| File | Pages | Role | Identity vs ELCA-1016 |
|---|---|---|---|
| coronary artery disease.pdf | 60 | Protocol | MATCH `ELCA-1016` |
| Tables and figures.pdf | 28 | TLF | FOREIGN (Moraleda supplementary appendix) |
| SAP_002(Common Warts).pdf | 16 | SAP | UNKNOWN (page 1 has no text layer) |

Those three files are not one study. The package gate must not assemble them into a single CSR. CSR Composer already showed Study Package Integrity `INCOMPLETE` for the loaded CARD protocol alone.

## Extraction

`extract_pdf` was started on the CAD protocol in `pipeline_library/`, using `gemma4:31b` at `http://127.0.0.1:11434`. Classification created 60 pages (54 native, 5 hybrid, 1 scanned). Text extraction wrote 1196 regions. The run then called local `gemma4:31b` for the scanned-page OCR path. Ollama reported the 17 GB model with `size_vram: 0`. After about 13 minutes the log said `LLM call failed (ollama): timed out`. The isolated process was stopped so further 600-second vision calls were not stacked. TLF and SAP were not extracted.

That is the same class of delay as the Phase 36.5 seven-page timeout: `PageProfiler` marks short or image-like pages `scanned`, and `OCRConsensus` calls `gemma4:31b`. `pip_bridge.py` was not modified. A change to that routing would be a protected-behavior change and was not implemented.

## Safeguards kept

- Protected hash `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec`.
- Extraction model `gemma4:31b`, local endpoint `http://127.0.0.1:11434`.
- Drafting `gemma4:latest` and embeddings `nomic-embed-text:latest` were not invoked.
- Original CSR template untouched.
- `accepted_for_population` and `POPULATED` unchanged.
- Foreign-study evidence still rejected.
- Historical Phase 36.5 and earlier artifacts were not overwritten.

## What remains open

- Fresh `extract_pdf` of the CAD, TLF, and SAP files.
- Browser file-picker upload of those three files.
- A permitted authenticated review decision.
- A new mixed-study CSR. One should not be generated from this set.
