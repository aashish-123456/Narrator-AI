# Phase 18 compatibility expansion

Phase status: FAILED.

This is not a claim that every document type is supported.

Local failures: 2.
Protected artifact differences: 0.
Browser tested: False.
Live OIDC: BLOCKED_EXTERNAL_CONFIGURATION.
Oncology table identities: UNASSESSED.
CSR status: REVIEW_REQUIRED.

Prior suites, redirected away from the Phase 6-17 directories:
- `python tests_phase9_gate.py` exit 1, passed 15, failed 1, skipped 0, 0.4s, FAILED.
- `python tests_phase10_table_integrity.py` exit 1, passed 11, failed 1, skipped 0, 0.25s, FAILED.
- `python tests_phase11_provenance.py` exit 1, passed 1, failed 1, skipped 0, 0.29s, FAILED.
- `python tests_phase12_provenance.py` exit 1, passed 10, failed 1, skipped 0, 0.21s, FAILED.
- `python tests_phase13_identity_review.py` exit 1, passed 4, failed 1, skipped 0, 0.22s, FAILED.
- `python tests_phase14_reviewer_adjudication.py` exit 1, passed 5, failed 1, skipped 0, 0.31s, FAILED.
- `python tests_phase15_reviewer_authorization.py` exit 0, passed 4, failed 0, skipped 0, 0.32s, PASSED.
- `python tests_phase16_oidc_validation.py` exit 0, passed 4, failed 0, skipped 0, 1.63s, PASSED.
- `python tests_regression.py` exit 0, passed 146, failed 0, skipped 0, 20.15s, PASSED.

DOCX and XLSX uploads are refused. Scanned text was not OCR-read. Encrypted files stay closed unless a test password is supplied to `page_surface`.
Identical SAP files are both retained. A repeated table with the same title, page, and document id requires review.
An absent footnotes field still becomes an empty list on the normalized row.

Code change: `page_surface` records image-only pages, mixed text and scanned pages, and encrypted files. An encrypted or unreadable protocol returns INCOMPLETE instead of raising. A matching amendment whose labeled primary endpoint differs from the protocol sets the package to REVIEW_REQUIRED. The indication label no longer treats `Analysis population:` as the study indication.
The production renderer, Phase 6 CSR, and population map were not edited.

Next actions: configure a real OIDC provider and repeat the review route in a browser. Add an authorized ingestion path before claiming DOCX, XLSX, or OCR support.
