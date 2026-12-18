# Phase 36.2 end-to-end CSR content quality

Phase status: **PARTIAL**.

This is an engineering content-quality audit of the three synthetic Phase 36 packages. It is not clinical validation, regulatory authorization, or production readiness. `POPULATED` remains 0. Final authorization remains blocked. Production OIDC remains `BLOCKED_NOT_CONFIGURED`.

The automated engineering checks for the targeted defects passed. Qualified clinical review was not performed, template placeholder zeros remain in unused disposition/deviation grids, and CARD §12.3 still shows a leftover “no matching source” sentence beside the SAE draft. Those prevent an overall PASS.

## Baseline inspected

Phase 36.1 artifacts under `oncology_phase36_acceptance/` were read first. `pip_bridge.py` SHA-256 matched `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec`. `extract_pdf` was not modified. The original Word template was not modified. Historical Phase 6–36.1 reports and production `csr_evidence.sqlite` were unchanged.

Rendered Phase 36 CSRs (CARD 29 pp, NEURO 28 pp, ONC 29 pp) were the pre-repair baseline.

## Highest-impact defects found in those artifacts

| Defect | Evidence | Impact | Fix |
|---|---|---|---|
| Title page marked `complete: true` while cover date stayed `[Dd month yyyy]` | CARD/ONC `title_page_validation.json` | Unresolved mandatory date looked approved | `title_page()` now records `report_date` as `NOT_FOUND` and forces `complete=false` |
| Synopsis `summary_efficacy` empty but `VERIFIED` | CARD/ONC `synopsis_validation.json` | Empty result looked validated | `synopsis()` now emits only template `SYNOPSIS_FIELDS`; empty facts are `NOT_FOUND` |
| SAE table also rendered under §12.2.2 | ONC p24 of Phase 36 CSR | Wrong safety placement | `ae_tlf_routing` skips SAE-titled tables; they stay in §12.3 |
| Figure caption leaked `<p>CSR-FIGURE:...` | CARD/ONC §10.1 PDF text | Broken visual placement | `insert_figures` / `insert_drafts` wrap HTML with `csr_export._wrap` |
| §12.7 invented ECG monitoring and 52-week follow-up | CARD/ONC p25 of Phase 36 CSR | Unsupported safety conclusion | `repair_safety_conclusions` no longer emits that sentence |
| Section 8 empty despite a verified objective | CARD/NEURO/ONC p13 | Missing relevant narrative | Existing population engine drafts were inserted; `gemma4:latest` executed locally |
| Drafting/embeddings `NOT_RUN` in Phase 36.1 | `model_execution_log.json` | Workflow not exercised | Drafting executed this phase; embeddings available but not required |

## Repairs implemented

Downstream only:

- `csr_study_intelligence.py` — report-date policy; template-aligned synopsis; stronger consistency checks
- `csr_content_quality.py` — section, table, figure, abbreviation and synopsis inventory helpers
- `csr_assembly.py` — SAE titles excluded from the AE incidence/summary bucket
- `csr_section_integrity.py` — no invented ECG/52-week safety conclusion
- `csr_content_intelligence.py` / `csr_population_engine.py` — HTML wrap for InsertFile
- `tests_phase36_2_quality.py` and `tests_phase36_2_acceptance.py`

Not changed: `extract_pdf`, `pip_bridge.py`, original template, production evidence, historical Phase 6–36.1 reports.

## Rendered Phase 36.2 documents

Fresh outputs:

- `synthetic_runs/SYN-P36-CARD-1001/phase36_syn-p36-card-1001.docx` / `.pdf` (30 pages)
- `synthetic_runs/SYN-P36-NEURO-2001/phase36_syn-p36-neuro-2001.docx` / `.pdf` (28 pages)
- `synthetic_runs/SYN-P36-ONC-3001/phase36_syn-p36-onc-3001.docx` / `.pdf` (28 pages)

Inspected pages (PDF text plus previews 1, 3, 4, 7, 13, 19, 24):

- Cover and §1 show the correct study title and protocol number. Neurology has no sponsor row. Report date remains `[Dd month yyyy]`.
- §2 synopsis uses verified labels only. ONC planned N stays `[to be entered]` because 30 vs 36 is an open conflict. Analysed N stays unresolved for all three.
- §8 now contains a labelled draft of the verified primary objective.
- CARD §11.2 / §11.4 keep both ages 64 and 70 and say neither value is selected.
- CARD §10.2 quotes the 1-of-20 deviation. CARD §12.2.2 keeps AE `8/20 (40.0%)`. CARD §12.3 drafts SAE `2/20 (10.0%)`.
- ONC SAE table is under §12.3 and §14 home subsection §12.3. §12.2.2 now says no matching AE incidence source.
- Foreign `99.0%` is absent. `52 weeks` / invented ECG conclusions are absent.
- Figure HTML tags no longer leak; CARD source disposition figure is visible on p19.
- Semantic rerun text is identical. Byte hashes remain different and are not required.

## Models

- Extraction `gemma4:31b` at `http://127.0.0.1:11434`: configured; this run `llm_calls` 0 because the text-layer protocol already contained the study id and objective. Equivalence PASS.
- Drafting `gemma4:latest`: EXECUTED locally. CARD 1 call / 6 responses used; Neurology 1 / 2; Oncology 1 / 2. Conflict and NA headings were not sent. Model numbers were checked against source evidence.
- Embeddings `nomic-embed-text:latest`: available locally, `NOT_RUN` because labelled-package retrieval does not require embeddings.
- External inference: none.

## Tests

Focused: `python tests_phase36_2_quality.py` — 9 passed.

Acceptance: `python tests_phase36_2_acceptance.py` — engineering checks passed.

Safe regressions: phases 9–16, `tests_phase36_1_repair.py`, `tests_regression.py` (137), `tests_export_bridge.py` (23), `tests_csr_intelligence.py` (18), `tests_master_prompt.py` (48), `tests_csr_section_integrity.py` (6), `tests_frontmatter_direct.py` (49). Combined focused + safe suites: **354 passed, 0 failed**.

Not run: `tests_phase17` through `tests_phase36_acceptance` (would rewrite historical artifacts), `tests_frontmatter.py` (pytest missing), browser verification, production OIDC, qualified clinical review.

Protected differences: 0. Template unchanged: true. `pip_bridge.py` unchanged: true. Production database unchanged: true.

## Remaining limitations

- Template Table IV / Table V still contain placeholder zeros (`LOST TO FOLLOW UP (0)`, deviation cells `0`). The template was not edited. Those zeros are not source-derived safety results.
- CARD §12.3 still also contains the export fallback “No directly matching source evidence” under the SAE draft, because fill_template writes that sentence when no SAE table is in the insertable list.
- Template §5 ethics/consent boilerplate still asserts Helsinki/GCP conduct. That is template text, not study evidence.
- Neurology sponsor, analysed N, and ONC planned N remain unresolved.
- Scanned PNG OCR remains `NOT_RUN`.
- Production authentication is unconfigured.
- No qualified clinical review was performed.
- Word COM archives are not byte-identical across reruns.

`POPULATED` is still 0. These drafts are not approved and do not authorize a CSR.
