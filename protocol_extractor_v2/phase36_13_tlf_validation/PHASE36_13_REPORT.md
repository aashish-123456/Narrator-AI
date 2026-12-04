# Phase 36.13 — TLF Detection Completeness & Ground-Truth Validation

**Status:** `PASS_WITH_WARNINGS`

## Summary

- **Per-page fallback** integrated via `tlf_page_discovery.discover_document()` merging structural, extraction-region, text-layout, `_TLF_PAGE_RE` heuristic, and optional Tesseract OCR.
- **Default CSR build** remains **ALL_TABLE_PAGES**; **RESULTS_TLF** available in shadow UI and manifest only.
- **Ground truth:** 32 manually curated pages in `TLF_GROUND_TRUTH.csv` (independent of intelligence output).

## Metrics (labelled sample only)

| Task | Precision | Recall | F1 |
|------|-----------|--------|-----|
| Table-page detection | 0.955 | 0.875 | 0.913 |
| Results-TLF classification | 0.500 | 0.545 | 0.522 |

False negatives (page detection sample): pages labelled `has_table=1` but not in ALL_TABLE manifest — see reconciliation + GT notes (often borderline/heuristic pages 55, 137).

False positives (sample): 1 non-table page flagged structural/heuristic.

Results-TLF errors: protocol design / SAP tables sometimes classified as CANDIDATE; supplementary front-matter pages in ALL_TABLE but not always in RESULTS_TLF (by design).

## Count reconciliation

| Metric | Value |
|--------|------|
| Table records | 61 |
| Unique table-bearing pages | 61 |
| ALL_TABLE_PAGES | 61 (+14 vs 36.12 from per-page fallback) |
| RESULTS_TLF pages | 34 |
| Fallback pages (discovery) | see orchestrator summary |

See `TLF_COUNT_RECONCILIATION.csv`.

## Shadow routing

`ALL_TABLE_VS_RESULTS_TLF.csv` — 27 pages ALL-only (mostly front supplementary + protocol design grids); shared pages = results layer subset.

## Continuation

2 groups exported — manual review rows in `CONTINUATION_VALIDATION.csv` (status PENDING).

## Protected artifacts

- `pip_bridge.py` — unchanged (hash vs 36.9 still **differs** as before 36.13).
- CSR template — matches 36.9 baseline.
- `study_package_gate.py` — changed only for prior SAP exclusion in embedded view (36.12/36.13).

## UI

Table review workspace: PDF page preview, fitz grid preview, shadow comparison toggle, separate confidence scores.

## Not claimed

Clinical validation, POPULATED, regulatory readiness, full-document F1 (sample-limited).

## Next

Tune results-TLF rules for protocol-design vs supplementary; expand ground truth; continuation manual sign-off.
