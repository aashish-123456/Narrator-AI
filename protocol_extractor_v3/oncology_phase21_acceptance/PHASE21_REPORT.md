# Phase 21 acceptance

Phase status: FAIL.

This is not a full pass. The oncology CSR remains REVIEW_REQUIRED and was not rewritten.

Protected file changes during this run: 0.
Historical Phase 17 sqlite hash matches the current file: True.
Byte-level restoration of that historical database: UNVERIFIABLE. The historical hash was not replaced.

Local gates:
- footnotes: PASS
- upload service: PASS
- packages: PASS
- clinical evidence: PASS
- shadow resume: PASS
- OCR: BLOCKED
- Word/PDF exporter: BLOCKED
- browser and OIDC: BLOCKED_NOT_CONFIGURED

The upload results came from `csr_upload_service.process_upload`, which `pdf_extractor_ui._extract_batch` calls. Gemma `extract_pdf` was not called. DOCX and XLSX results are synthetic. A text PDF is marked `legacy_extract`, and that Gemma follow-up was not run.

Phase 17 recorded csr_evidence.sqlite as 0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2. Phase 19 tests_export_bridge.prepare wrote synthetic package STUDY-1 into that file. Those rows were deleted. No byte backup exists in the Phase 17 baseline directory, so the original bytes cannot be restored. A matching row count is not restoration. The historical hash was not replaced.

Suites:
- `python tests_phase9_gate.py` status FAIL, passed 15, failed 1
- `python tests_phase10_table_integrity.py` status PASS, passed 12, failed 0
- `python tests_phase11_provenance.py` status PASS, passed 2, failed 0
- `python tests_phase12_provenance.py` status PASS, passed 11, failed 0
- `python tests_phase13_identity_review.py` status PASS, passed 5, failed 0
- `python tests_phase14_reviewer_adjudication.py` status PASS, passed 6, failed 0
- `python tests_phase15_reviewer_authorization.py` status PASS, passed 4, failed 0
- `python tests_phase16_oidc_validation.py` status PASS, passed 4, failed 0
- `python tests_regression.py` status PASS, passed 146, failed 0
- `python tests_export_bridge.py` status FAIL, passed 22, failed 1
- `python tests_csr_intelligence.py` status PASS, passed 18, failed 0
- `python tests_master_prompt.py` status PASS, passed 48, failed 0
- `python tests_csr_section_integrity.py` status PASS, passed 6, failed 0
- `python tests_phase17_combined.py` status NOT_RUN. Rewrites the Phase 17 report directory.
- `python tests_phase18_compatibility.py` status NOT_RUN. Rewrites the Phase 18 report directory and still expects the old footnote coercion.
- `python tests_phase19_compatibility.py` status NOT_RUN. Rewrites the Phase 19 report directory and exits on the historical sqlite mismatch.
- `python tests_phase20_compatibility.py` status NOT_RUN. Rewrites the Phase 20 baseline reports.
- `python tests_frontmatter.py` status NOT_RUN. pytest is not installed.
- `python tests_post_extraction.py` status NOT_RUN. Writes the oncology post-extraction pilot directory.
