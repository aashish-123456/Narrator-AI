# Phase 20 ingestion and validation

Phase status: FAIL.

This is not a full pass. The oncology CSR remains REVIEW_REQUIRED. Gemma extraction and the production Word exporter were not called.

Protected file changes during this run: 0.
Historical Phase 17 sqlite hash matches the current file: True.
Browser and live OIDC: BLOCKED.

Adapter results are synthetic. They are not production-upload acceptance.
- text_pdf: PASS through pymupdf-text.
- scanned_pdf: REVIEW_REQUIRED through detection-plus-ocr-status.
- docx: PASS through ooxml.
- xlsx: PASS through openpyxl.
- encrypted_pdf: PASS through explicit-password-argument.
- corrupt_pdf: PASS through pymupdf.

Suites:
- `python tests_phase9_gate.py` status FAIL, exit 1, passed 15, failed 1, production database unchanged True.
- `python tests_phase10_table_integrity.py` status PASS, exit 0, passed 12, failed 0, production database unchanged True.
- `python tests_phase11_provenance.py` status PASS, exit 0, passed 2, failed 0, production database unchanged True.
- `python tests_phase12_provenance.py` status PASS, exit 0, passed 11, failed 0, production database unchanged True.
- `python tests_phase13_identity_review.py` status PASS, exit 0, passed 5, failed 0, production database unchanged True.
- `python tests_phase14_reviewer_adjudication.py` status PASS, exit 0, passed 6, failed 0, production database unchanged True.
- `python tests_phase15_reviewer_authorization.py` status PASS, exit 0, passed 4, failed 0, production database unchanged True.
- `python tests_phase16_oidc_validation.py` status PASS, exit 0, passed 4, failed 0, production database unchanged True.
- `python tests_regression.py` status PASS, exit 0, passed 146, failed 0, production database unchanged True.
- `python tests_export_bridge.py` status FAIL, exit 1, passed None, failed None, production database unchanged True.
- `python tests_csr_intelligence.py` status PASS, exit 0, passed 18, failed 0, production database unchanged True.
- `python tests_master_prompt.py` status PASS, exit 0, passed 48, failed 0, production database unchanged True.
- `python tests_csr_section_integrity.py` status PASS, exit 0, passed 6, failed 0, production database unchanged True.

OCR remains unavailable unless a local tesseract binary is installed. Unreadable pages are review-required and are not empty results.
Formulas without a cached workbook value stay uncalculated.
Shadow drafts use an injected client. They are not promoted.
