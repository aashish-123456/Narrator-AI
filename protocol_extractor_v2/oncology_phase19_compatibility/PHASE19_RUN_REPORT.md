# Phase 19 compatibility

Phase status: FAIL.

This is not a full pass and it is not regulatory approval. The oncology CSR remains REVIEW_REQUIRED.

Local check failures: 0.
Protected artifact differences: 1. `csr_evidence.sqlite` is not byte-identical to the Phase 17 baseline. `tests_export_bridge.prepare` wrote a synthetic STUDY-1 package into the default database. Those rows were deleted. The MED1-202201 package still has 1150 rows. The expected hash was not updated. Later suite runs set `CSR_EVIDENCE_DB` to an isolated file.
Browser tested: no.
Live OIDC: BLOCKED.
extract_pdf and fill_template: not called.
Table identities for the stored oncology candidates: UNASSESSED.

Input checks:
- text_pdf: PASS, ingestion IMPLEMENTED_TEXT_LAYER, coverage PASS.
- scanned_pdf: PASS, ingestion DETECTION_ONLY, coverage INCOMPLETE.
- mixed_pdf: PASS, ingestion TEXT_LAYER_PLUS_DETECTION, coverage PARTIAL.
- docx: PASS, ingestion NOT_IN_UPLOAD_PATH, coverage UNSUPPORTED.
- xlsx: PASS, ingestion NOT_IN_UPLOAD_PATH, coverage UNSUPPORTED.
- encrypted_pdf: PASS, ingestion DETECTION_ONLY, coverage INCOMPLETE.
- empty_pdf: PASS, ingestion IMPLEMENTED_TEXT_LAYER, coverage INCOMPLETE.
- corrupt_pdf: PASS, ingestion IMPLEMENTED_TEXT_LAYER, coverage INCOMPLETE.

Suites:
- `python tests_phase9_gate.py` status PASS, exit 0, passed 16, failed 0, skipped 0, 0.94s.
- `python tests_phase10_table_integrity.py` status PASS, exit 0, passed 12, failed 0, skipped 0, 0.24s.
- `python tests_phase11_provenance.py` status PASS, exit 0, passed 2, failed 0, skipped 0, 0.35s.
- `python tests_phase12_provenance.py` status PASS, exit 0, passed 11, failed 0, skipped 0, 1.0s.
- `python tests_phase13_identity_review.py` status PASS, exit 0, passed 5, failed 0, skipped 0, 0.54s.
- `python tests_phase14_reviewer_adjudication.py` status PASS, exit 0, passed 6, failed 0, skipped 0, 0.25s.
- `python tests_phase15_reviewer_authorization.py` status PASS, exit 0, passed 4, failed 0, skipped 0, 0.24s.
- `python tests_phase16_oidc_validation.py` status PASS, exit 0, passed 4, failed 0, skipped 0, 0.66s.
- `python tests_regression.py` status PASS, exit 0, passed 137, failed 0, skipped 0, 25.45s.
- `python tests_export_bridge.py` status PASS, exit 0, passed 23, failed 0, skipped 0, 3.02s.
- `python tests_csr_intelligence.py` status PASS, exit 0, passed 18, failed 0, skipped 0, 2.47s.
- `python tests_master_prompt.py` status PASS, exit 0, passed 48, failed 0, skipped 0, 2.17s.
- `python tests_csr_section_integrity.py` status PASS, exit 0, passed 6, failed 0, skipped 0, 0.24s.
- `python tests_frontmatter.py` status BLOCKED, exit 1, passed None, failed None, skipped 0, 0.08s.
- `python -c "import tests_tlf_render_v4 and call test_*"` status PASS, exit 0, passed 4, failed 0, skipped 0, 0.0s.
- `python -c "import tests_population_prompts and call test_*"` status PASS, exit 0, passed 5, failed 0, skipped 0, 0.01s.
- `python tests_phase18_compatibility.py` status NOT_TESTED, exit None, passed None, failed None, skipped None, 0s.

DOCX, XLSX, OCR, production password entry, the Word exporter, and browser review remain unsupported or not tested.
An absent footnotes field still becomes an empty list.
