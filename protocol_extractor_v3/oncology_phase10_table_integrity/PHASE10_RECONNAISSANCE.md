# Phase 10 reconnaissance

## Where the table object was dropped

`evidence_items.structured_content` for each of the 19 candidate tables is a JSON object with `kind`, `table`, `caption`, and `title`. The `table` object has `headers` and `rows` only. There is no `grid`, `footnotes`, `abbreviations`, or table-number field.

`csr_post_extraction.normalize_evidence` reads `grid`, `table_grid`, or `rows` from `structured_content`. It does not copy `structured_content.table`. `render_table_block` then stores that missing grid and substitutes the title `Extracted table` when the title column is empty. The production renderer, `csr_export.fill_template`, was not called.

## Phase 10 candidate

`csr_phase10_table_integrity.build_candidate` deep-copies `structured_content` and keeps `table` as `original_table`. Headers, rows, title, caption, and provenance columns are copied as stored. Missing footnotes, abbreviations, and table numbers stay absent. Comparison uses equality and does not rewrite either object. JSON serialization keeps the same `headers` and `rows`.

## Identity fields that exist

For all 19 rows the stored values are `identity_status` `UNASSESSED`, `study_id` `MED1-202201`, `document_id` and `document_name` `Oncology study tables..pdf`, `source_origin` `SEPARATE_DOCUMENT`, and `original_heading` `Supplementary appendix 1`. `parent_heading_id` is empty. No row has an artifact study identifier, protocol identifier, footnote, or abbreviation. Title text and the package study id were not treated as proof.

## Files

Inspected: `evidence_store.py`, `csr_post_extraction.py`, `csr_phase9_gate.py`, and the Phase 9 identity audit. Added `csr_phase10_table_integrity.py` and `tests_phase10_table_integrity.py`. Phase 9 artifacts and the Phase 6 baseline were not edited.
