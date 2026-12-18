# Phase 36.11 report

**PARTIAL.** Page 3 has a traced OCR result and the document stays partially extracted. This is not a complete ELCA-1016 extraction and it does not authorize a CSR.

## Root cause

The Tesseract transcript was written to `oncology_phase36_9_acceptance/page3_ocr/page3.txt`. Nothing in the extraction library reads that file. `CoverageValidator` never ran, so `documents.coverage_pct` stayed 0 and `documents.status` stayed `processing`. Page 3 is `scanned`, has 0 native text regions, and its library page coverage is 0. The 1,196 native text regions on the other pages were already stored, but a page transcript outside the library could not change that state.

The overlay in `csr_page_extraction.py` records the transcript beside the library. It does not update `pip.sqlite`.

## Changed files

| File | Purpose |
|---|---|
| `csr_page_extraction.py` | OCR record, page outcome, coverage, read-only library posture |
| `tests_phase36_11_ocr.py` | Native, scanned, mixed, illegible, failure, crash, ELCA, and synthetic checks |
| `phase36_11_acceptance/elca_page3_ocr.json` | Page 3 provenance and document posture |
| `phase36_11_acceptance/_posture.py` | Built that JSON from the existing transcript |

`extract_pdf` and `pip_bridge.py` were not modified.

## Page 3 provenance

| Field | Value |
|---|---|
| Document | `fccb3d2f525c4a2caf46279f12045359` |
| File | `coronary artery disease.pdf` |
| SHA-256 | `b0f35fe25a1b70d477d4e9c6c79eb99adc3f76d7976d2c5eccbfb3dd590a959e` |
| Page | 3, kind `scanned`, native characters 0 |
| Engine | tesseract v5.4.0.20240606 |
| Method | `image_to_string` |
| Recorded | 2026-10-20T18:52:00Z |
| Transcript SHA-256 | `15167f5707993248cf392f1bda966bd130003b5c61b2cdb895de9139984d3d92` |
| Length | 1,486 characters in the file, 1,485 after stripping the trailing newline |
| Native text replaced | false |

The readable body matches the sponsor declaration already known from the page image: Spectranetics Corporation, protocol ELCA-1016, version 1.0, 12 October 2016, and the declaration paragraph. Two lines stay unverified and were not corrected:

- `lalso agree to comply with cGMP practices for providing the study device for human use.`
- `Pa? cia Zofl? OLE`

The transcript is line-oriented. It is not a reconstructed table. The printed name under the signature was left as OCR produced it and was not treated as a verified signature.

## Document state

| Measure | Before | After this overlay |
|---|---|---|
| Library status | `processing` | `processing` (unchanged) |
| Library `coverage_pct` | 0 | 0 (unchanged) |
| Library file bytes | partial extract | same bytes after the read |
| Page outcomes | not represented for the sidecar | 59 `NATIVE_EXTRACTION_COMPLETE`, 1 `OCR_REQUIRES_MANUAL_VERIFICATION` |
| Overlay document state | — | `PARTIALLY_EXTRACTED` |
| Validated text-page coverage | — | 98.33 (59/60) |
| Recorded transcript coverage | — | 100 (60/60), including the unverified OCR page |
| Pending regions | 54 | 54 |

Coverage counts a page only when its text outcome is native-complete or OCR-complete without a verification warning. Page 3 is recorded and excluded from the 59. One finished page cannot make the result 100, and the recorded transcript count is not left at zero. The library CoverageValidator value remains 0 because that validator has not run. Pending table, figure, and index regions keep the document partial even though 59 pages have a text layer.

## Tests

| Command | Exit | Passed | Failed |
|---|---|---|---|
| `python tests_phase36_11_ocr.py` | 0 | 6 | 0 |
| `python tests_phase36_10_content.py` | 0 | 8 | 0 |
| `python tests_phase36_9_security.py` | 0 | 4 | 0 |
| `python tests_phase36_5_review.py` | 0 | 4 | 0 |

The synthetic PDF `phase36_10_acceptance/synthetic_csr/SYN-P3610_b.pdf` still contains `SYN-P369-8801`, `Draft, not approved.`, and `1/10 (10.0%)`. `ELCA-1016` and `A-101-WART-303` are absent. `POPULATED` is false.

Skipped: `tests_regression.py` and historical acceptance suites, because those runs can write protected databases or overwrite saved artifacts. The 60-page `gemma4:31b` vision job was not run.

## Protected hashes

`pip_bridge.py` remains `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec`. The CSR template remains `c2434c646ca4441b06bb0735ead8d1a00e85da8d3fc3bf782dc8f0747875dd77`.

## Gates

| Gate | Status |
|---|---|
| OIDC | `BLOCKED_NOT_CONFIGURED` |
| Production security | not ready |
| Clinical review | `NOT_VERIFIED` |
| `POPULATED` | false |
| ELCA generation | blocked |

ELCA-1016 generation stays blocked until all of these are true:

- every required page has a validated terminal outcome, including a verified page 3;
- the library reaches a validated complete status rather than `processing`;
- a same-study SAP is supplied and matched;
- a same-study TLF is supplied and matched;
- evidence mapping and document checks pass;
- an authorized reviewer accepts the exact content version.

The Common Warts SAP and the foreign supplementary TLF stay excluded. No ELCA CSR was generated.

## Requirements

| Requirement | Status | Evidence |
|---|---|---|
| Page-level OCR provenance | PASS | `elca_page3_ocr.json` |
| Native text preserved | PASS | `native_text_replaced` false; page 3 native characters 0 |
| Uncertain OCR kept uncertain | PASS | Two flagged lines, no guessed replacement |
| Document remains partial | PASS | `PARTIALLY_EXTRACTED`, 54 pending regions |
| Coverage is neither 0 nor 100 | PASS | 98.33 validated; library value still 0 |
| Library not overwritten | PASS | Byte comparison in the ELCA test |
| Worker crash stays failed | PASS | Crash test |
| Synthetic CSR regression | PASS | PDF strings confirmed |
| OIDC | BLOCKED | Live host fail-closed |
| Clinical review | NOT_VERIFIED | No reviewer session |
| Complete ELCA extraction | BLOCKED | Page 3 unverified; pending regions remain |
