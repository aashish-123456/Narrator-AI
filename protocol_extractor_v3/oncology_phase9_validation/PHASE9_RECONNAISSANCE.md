# Phase 9 reconnaissance

Inspection was done before the gate was added. The oncology package was not re-extracted.

## Current flow

Stored Gemma output lives in `csr_evidence.sqlite` as schema `evidence-store-1`, extraction schema `registry2_gridcontent`. `EvidenceStore.load_items` returns package rows and parses `structured_content`. `EvidenceStore.save_registry` deletes and replaces a package. The gate calls only `load_items`.

`csr_post_extraction.normalize_evidence` copies evidence id, document id, source role, study id, page, content type, text, title, caption, identity status, and a grid only when `structured_content` contains `grid`, `table_grid`, or `rows`.

`csr_template_intelligence.contract_for_heading` builds `ExpectedContentContract` version `expected-contract-1` from `csr_content_contracts` and the semantic profiles. `build_contracts` assigns stable heading ids and parent ids for the 33 `CSR_HEADINGS`.

The post-extraction path then runs heading intent, separate Protocol/SAP and TLF retrieval, `evidence_packet`, a deterministic draft, and `validate_candidate`. `CSR_POST_EXTRACTION_USE_LLM` stays off. The pilot ledger is `oncology_post_extraction_pilot/template_section_status.json`.

Production rendering is `csr_export.fill_template`. The production population map and DOCX for this baseline are `oncology_phase6_deterministic/population_map.json` and `oncology_phase6_deterministic/ONCOLOGY_PHASE3_DETERMINISTIC.docx`. Jev is not installed.

## Safeguards already present

- Quarantine ids `Q-S3`, `Q-S4`, `Q-S5`, and `Q-S4-DUPLICATE-ROW-RECOVERY` are excluded.
- A different stored `study_id` is rejected before selection.
- `UNASSESSED` is not treated as verified identity.
- A missing observed result is not drafted as a zero-event finding.
- Candidate population eligibility was hard-coded false.
- Phase 6, Phase 7, and Phase 7A directories are outside this gate.

## Gaps found

- The pilot sufficiency flag used a title regex. The template contract does not require a table for every safety heading. Heading 12.2 is a parent adverse-event heading with `CHILD_SECTION_STATUS`.
- Real TLF grids are stored at `structured_content.table.headers` and `structured_content.table.rows`. The normalizer does not copy that object, so the candidate block loses it.
- All 1,150 package rows have `identity_status` `UNASSESSED`. The row `study_id` is the package id. That is not artifact verification. Titles are empty on the inspected TLF sample.
- There is no separate machine eligibility decision between the packet and production population.
- The pilot ledger has no wrong-study, contract-review, or table-preservation result.

## Implementation point

`csr_phase9_gate.py` sits after packet construction and before any population writer. It extends `expected-contract-1` with the reviewed fields, verifies identity from stored fields, and returns one controlled status per heading. It does not call `save_registry`, `fill_template`, or a model.

## Files changed

- Added `protocol_extractor_v2/csr_phase9_gate.py`.
- Added `protocol_extractor_v2/tests_phase9_gate.py`.
- Added the artifacts in `protocol_extractor_v2/oncology_phase9_validation/`.

`csr_post_extraction.py`, the evidence database, the Phase 6 baseline, and the prior pilot ledger were not edited.
