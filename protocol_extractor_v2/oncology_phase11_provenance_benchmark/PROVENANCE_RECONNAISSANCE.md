# Phase 11A provenance reconnaissance

The 19 table rows were read from `csr_evidence.sqlite`, package `MED1-202201`, schema `evidence-store-1`. No PDF was opened and no model was called.

## What the evidence row stores

Each row has `document_id` and `document_name` `Oncology study tables..pdf`, `source_origin` `SEPARATE_DOCUMENT`, `original_heading` `Supplementary appendix 1`, a page number, `page_range`, `original_order`, and `document_hash` `3396619216b4beccf9addfd1b806f8c0b8037e479b0e3e16f91509c39b23d089`. That hash is the evidence-store content hash, also stored on the package row. It is not the PDF file hash.

`identity_status` is `UNASSESSED`. `study_id` is `MED1-202201`, the same value as the package. `extraction_method` is `existing_extraction_pipeline`. `extraction_confidence` is null. `parent_heading_id`, `source_version`, and `domain` are empty. `structured_content` contains `kind`, `table`, `title`, and `caption`. `table` contains `headers` and `rows`.

## What normalization drops

`normalize_evidence` keeps the evidence id, document id, source role, page number, text, column title, column caption, and identity status. It does not copy `document_hash`, `original_heading`, `page_range`, `original_order`, `source_origin`, or `structured_content.table`. Its grid stays empty because it looks for `grid`, `table_grid`, or `rows`.

## What is not identity

The Phase 6 artifact register records document identity `MATCH` from shared supplement DOI `10.1016/s2468-1253(26)00163-9` and PDF sha256 `c38ac71525454e81ca85abf31dfab4ecf84a9c58f57f3ebd70497cd047e529f8`. Its identity rule says that document match is package provenance and `TABLE_STUDY_ID_ABSENT` is not a table-level id. Every inventory entry used here has `study_id_embedded` false.

A unique page can be linked to one inventory artifact. Pages 12 and 13 each contain more than one stored table, so those inventory numbers stay ambiguous. None of these links satisfy the table identity policy.

## Result

All 19 tables remain `UNASSESSED`. The missing material is a study or protocol identifier printed for the individual table, or a reviewer decision that does not use only the package id, filename, or supplement DOI.
