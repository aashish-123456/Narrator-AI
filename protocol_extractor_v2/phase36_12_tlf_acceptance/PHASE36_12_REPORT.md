# Phase 36.12 — TLF Structural Detection & Multi-CSR Pairing Acceptance

**Overall status:** `PASS_WITH_WARNINGS` (core RAPIDe-3 pairing verified; Gate **I** and **H** not fully satisfied — see below)
**Generated (UTC):** 2026-10-30T05:53:22.353994+00:00

## Executive summary

RAPIDe-3 composite PDF assessed with read-only harness. Protocol v1.0 TLF **33** table pages (reference 33). Amendment 4.1 TLF **10** (reference 10). SAP pages (211, 262) excluded from CSR TLF lists: **True**.

## Implementation inspected

- `study_package_gate.list_document_table_pages` — fitz `find_tables`, ≥2 populated rows (≥2 non-empty cells each).
- `study_package_gate.table_pages_in_protocol_window` — protocol span + front-matter (CSR 1 only) − SAP skip set.
- `study_package_gate.slice_pdf_page_list` — **sorts** pages ascending before `doc.select`.
- `study_package_gate.plan_csr_builds` — multi-CSR pairing.
- `study_package_gate.embedded_tlf_view` — extraction regions → `list_document_table_pages` → contiguous heuristic fallback; **no SAP filter** on single-document view.

## Gate results

- **A_structural_detection:** PARTIAL
- **B_protocol_pairing:** PASS
- **C_sap_isolation:** PASS
- **D_front_matter:** PASS
- **E_fallback:** PARTIAL
- **F_pdf_integrity:** PASS
- **G_table_identity:** PARTIAL
- **H_ui_api_consistency:** PARTIAL
- **I_regression_safety:** FAIL

## Defects / risks

1. **embedded_tlf_view** includes SAP table pages when used for single combined upload (no `_sap_page_numbers` filter). Multi-CSR `plan_csr_builds` path does exclude SAP.
2. **Partial structural detection:** no per-page text heuristic in `plan_csr_builds`; borderless/scanned tables may be omitted.
3. **Protocol boundary overlap:** physical page 118 may appear in both protocol spans if it contains tables (shared boundary between v1.0 and Amendment 4.1).
4. **slice_pdf_page_list** preserves ascending physical order, not caller input order.

## Test totals

Passed: 10, Failed: 4, Partial: 2, Skipped: 0

## Protected hashes

See `PROTECTED_HASH_VERIFICATION.txt`. pip_bridge match: False. Template match: True.

## Artifacts

- `TLF_PAGE_SELECTION.csv`, `TABLE_IDENTITY_REGISTER.csv`, `CSR_TLF_PAGE_MAPPING.csv`
- `TLF_*.pdf` per CSR
- `PHASE36_12_SUMMARY.json`

**POPULATED:** not set. Clinical table identity largely `UNRESOLVED` / `NOT_REVIEWED`.

## Next phase

Phase 36.13 (recommended): SAP exclusion in `embedded_tlf_view`; per-page fallback merge for pairing; boundary overlap rule at shared protocol/amendment page; optional `slice_pdf_page_list` input-order preservation.