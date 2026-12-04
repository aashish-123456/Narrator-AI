# Phase 12 reconnaissance

## Data flow

`evidence_store.load_items` returns stored rows. Table cells are in `structured_content.table.headers` and `structured_content.table.rows`. `normalize_evidence` previously looked only for `grid`, `table_grid`, or top-level `rows`, so that object was dropped. `render_table_block` then copied `grid`, which was empty, and did not carry `original_table`. Phase 10 recorded that loss. Phase 11 showed the provenance columns were on the evidence row and absent from the normalized object. Phase 9 left all 19 tables `UNASSESSED`. The Phase 6 register records document-level DOI provenance and `TABLE_STUDY_ID_ABSENT` for each inventory table.

## Change

`_copy_stored_table` deep-copies a table only when `headers` and `rows` are lists. An incomplete object stays null and is marked `INCOMPLETE`. A second normalization reads `original_table` from the already normalized record, so the copy is not lost. Provenance fields are copied only when the source record has the key. Package study id, filename, and DOI are not written over a missing field. `render_table_block` now passes `original_table` through and still does not rebuild a grid. The production Word renderer was not changed.

## Review pages

The registered PDF hash matched `c38ac71525454e81ca85abf31dfab4ecf84a9c58f57f3ebd70497cd047e529f8` before the pages were rasterized. Page text was not extracted. Pages 12 and 13 stay ambiguous. No identity decision was promoted.
