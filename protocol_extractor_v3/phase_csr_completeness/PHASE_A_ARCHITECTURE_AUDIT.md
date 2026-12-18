# PHASE A — Architecture audit (Phase 0)

**Study:** PHA022121-C306 (Deucrictibant RAPIDe-3)  
**Reference benchmark:** `A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744.pdf` (152 pages)  
**Current output:** `Deucrictibant_openrouter_e2e.docx` (135,504 bytes, 9 Word tables)  
**Template:** `C:\Users\aashish\Downloads\Clinical_Study_Report_template_Version 2.0.doc`  
**Template SHA-256:** `c2434c646ca4441b06bb0735ead8d1a00e85da8d3fc3bf782dc8f0747875dd77`

## 1. Entry points and execution path

| Step | Component | Path |
|------|-----------|------|
| UI entry | Streamlit CSR Composer | `protocol_extractor.py` → `pdf_extractor_ui.render_pdf_extractor()` |
| Content build | Background job / Build button | `csr_ui_jobs.py`, `pdf_extractor_ui` (`_build_protocol`, `_build_tlf`, `_build_figures_*`) |
| CLI / E2E | `csr_tool/build_reference_csr.py`, `_gemma4_cloud_e2e_compare.py` | `csr_tool/csr_build_package.extract_package` → `csr_export.fill_template` |
| PDF ingest | 18-agent pipeline | `pip_bridge.extract_pdf` (unchanged per spec) |
| Word assembly | COM HTML inserts | `csr_export.fill_template` → `_fill_once` |
| PDF optional | `csr_export.export_pdf_from_docx` / background job | Post-docx |

### End-to-end data flow (simplified)

```mermaid
flowchart LR
  upload[Protocol SAP TLF PDFs] --> extract[pip_bridge.extract_pdf]
  extract --> gate[study_package_gate.assess_package]
  extract --> page[csr_builder.build_csr_title_page]
  extract --> tlf[csr_assembly.collect_tlf_items]
  extract --> fig[csr_figures.collect_figures]
  page --> synopsis[csr_synopsis.build_csr_synopsis]
  tlf --> fill[csr_export.fill_template]
  page --> fill
  synopsis --> fill
  fig --> fill
  fill --> docx[CSR.docx]
```

## 2. Agents and modules (existing)

- **Extraction:** `pip_bridge` multi-agent PDF pipeline (layout + vision); **not modified** in Phase 0.
- **Study package:** `study_package_gate` — document typing, identity, logical sources (protocol/SAP/TLF embedded).
- **Section engines:** `csr_builder`, `csr_section95`, `csr_section11`, `csr_section12_evidence`, `section12_extractor/generator/reconcile`.
- **TLF:** `csr_assembly` (layout + vision Table S*, protocol tables), `csr_tlf_render_v4`.
- **Semantic routing:** `csr_section11.efficacy_tlf_routing`, `csr_assembly.ae_tlf_routing`, `section12_contracts`.
- **Optional RAG:** `csr_rag_bridge` (UI path when enabled) → `section_bundles`.
- **Export:** `csr_export.fill_template` (Word COM), template `Clinical_Study_Report_template_Version 2.0.doc`.

## 3. Completeness and fallback behaviour (current)

- **POPULATED vs text inserted:** Export `placed[]` log; `csr_section_validation`; rulebook G7 “Not available” when no TLF.
- **Hardcoded fallbacks:** §11.5.2–11.5.5 mandated statements; §13 deterministic draft when no validated synthesis; empty-leaf sweeps → “Not Applicable”.
- **Known defect (Phase 0):** Upstream collects **56 TLFs**; current DOCX retains **~9** Word tables and **0** `Table S*` captions — **assembly gap**, not extraction gap.

## 4. Reference vs current (structural)

| Metric | Reference PDF | Current DOCX |
|--------|---------------|--------------|
| Pages | 152 | ~76 (user-reported; text chars 185,485) |
| Table S* in body | Yes | **No** |
| §10 result tables | Yes | Not Applicable placeholders |
| §11.5.1 result tables | Yes | Headings/statements only |
| §12.2.2 AE tables | Yes | “no source evidence” in build log |
| §14 full mirror | Yes | Not populated in placed log |

## 5. Configuration note (non-blocking for Phase 0)

Master spec requires **local inference only**; deployment `.env` sets `CSR_LLM_PROVIDER=openrouter`. Reconcile in Phase 1 — does not block architecture audit.

## 6. Phase 0 outputs

- `CURRENT_CSR_GAP_ANALYSIS.csv`
- `SECTION_COVERAGE_MATRIX.csv`
- `EXISTING_ENGINE_REUSE_MAP.csv`
- `SOURCE_TO_CSR_COVERAGE_SUMMARY.md` (this run)

## 7. Phase 0 verdict

**Status: PARTIAL — Phase 1 may proceed with mandatory blocker documented**

| Gate | Result |
|------|--------|
| Architecture traced | PASS |
| Reuse map documented | PASS |
| Gap analysis vs reference | PASS |
| Code changes in Phase 0 | **None** (per spec) |
| Mandatory blocker | **Word export fails to embed collected TLFs** (G001–G004) — must be resolved in Phase 5 before claiming completeness |

## 8. Next phase

**Phase 1 — Document package intelligence:** extend `study_package_gate` / inventory exports (`DOCUMENT_INVENTORY.csv`, `STUDY_IDENTITY_RECONCILIATION.csv`) without altering `extract_pdf` or `pip_bridge.py`.

Parallel **Phase 5 repair** (early TLF placement, bundle empty-list guard) already started in `csr_export.py` — track under Phase 5, not Phase 0 sign-off.
