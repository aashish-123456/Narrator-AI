# Phase 36.7 study package isolation and extraction reliability

Phase status: **PARTIAL**.

This is not a completed ELCA-1016 CSR, and it is not clinical validation or production readiness.

| Layer | Status |
|---|---|
| Source identity and package isolation | PASS for classification and quarantine |
| Extraction completion | NOT_COMPLETED |
| Extraction correctness | NOT_COMPLETED |
| Evidence traceability | NOT_READY |
| CSR draft generation | NOT_RUN |
| Rendered-document inspection | NOT_GENERATED |
| Authorization / OIDC | BLOCKED |
| Clinical review | NOT_VERIFIED |
| Production security | BLOCKED |
| Software tests | 30 passed, 0 failed |

## Root cause

The 60-page CAD protocol stopped inside local OCR of page 3, not during native text extraction.

Page 3 has no text layer and is a full-page image. The stored row is `scanned`. `OCRConsensus` called `gemma4:31b` at `http://127.0.0.1:11434`. The model was resident at about 17 GB with `size_vram: 0`. The existing 600-second Ollama timeout fired:

`LLM call failed (ollama): timed out`

The pipeline records that as an empty OCR result and marks the page failed. Table, figure, caption, and index agents were still pending. The document remains `processing` with coverage 0. The Study Library does not list it. It is not a complete protocol.

`extract_pdf` was not rerun. `pip_bridge.py` remains `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec`.

## Package

| File | Classification | Eligible for the ELCA-1016 CSR |
|---|---|---|
| `coronary artery disease.pdf` | MATCH `ELCA-1016` on the text layer | No. Extraction is incomplete. |
| `Tables and figures.pdf` | FOREIGN supplementary appendix | No |
| `SAP_002(Common Warts).pdf` | FOREIGN `A-101-WART-303` | No |

The SAP label is `Protocol: A-101-WART-303` on page 2. The previous pattern required two leading letters or digits, so that identifier was missed and the file stayed `UNKNOWN`. `study_package_gate.py` now accepts an identifier that contains a hyphen after the first character. No study name is hard-coded. A `FOREIGN` file still cannot be confirmed into the package.

The cover line on protocol page 1 is Spectranetics Corporation, with Study Protocol Number `ELCA-1016`, Version 1.0, dated 12 Oct 2016. The gate's sponsor field returned `CONTRACT RESEARCH ORGANIZATION`. That field was not treated as the verified sponsor.

`can_generate()` is false for this package. Hard blocking inside `fill_template` still requires `CSR_ENFORCE_STUDY_PACKAGE=1`. The default remains advisory because the existing regression tests lock that behavior. The default was not flipped.

## What was not produced

No new DOCX or PDF. No efficacy or safety results were filled. `POPULATED` remains 0. OIDC is still unconfigured.

## Next authorized action

Do not start another 60-page `extract_pdf` until a decision is made about the CPU vision timeout. A protected change would be required to alter OCR routing, the 600-second timeout, or the empty-result note. Separately, composition can be hard-blocked by setting `CSR_ENFORCE_STUDY_PACKAGE=1`. A same-study TLF and SAP are still required before an ELCA-1016 CSR can be drafted.
