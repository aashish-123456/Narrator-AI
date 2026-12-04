# Phase 17 combined validation

Phase status: FAILED.

This is not a claim that every document type is supported.

Local checks:
- Ingestion cases passed: 6; failed: 0.
- Provenance exact-cell check passed: True.
- SAE mapping stayed non-production and did not state zero events: True.
- Numeric table cells remained exact: True.
- Review queue and negative authorization passed: True.

Prior suites:
- `python tests_phase9_gate.py` exit 1, passed 15, failed 1, skipped 0, 0.31s, FAILED.
- `python tests_phase10_table_integrity.py` exit 1, passed 11, failed 1, skipped 0, 0.3s, FAILED.
- `python tests_phase11_provenance.py` exit 1, passed 1, failed 1, skipped 0, 0.49s, FAILED.
- `python tests_phase12_provenance.py` exit 1, passed 10, failed 1, skipped 0, 0.28s, FAILED.
- `python tests_phase13_identity_review.py` exit 1, passed 4, failed 1, skipped 0, 0.34s, FAILED.
- `python tests_phase14_reviewer_adjudication.py` exit 1, passed 5, failed 1, skipped 0, 0.33s, FAILED.
- `python tests_phase15_reviewer_authorization.py` exit 0, passed 4, failed 0, skipped 0, 0.38s, PASSED.
- `python tests_phase16_oidc_validation.py` exit 0, passed 4, failed 0, skipped 0, 1.22s, PASSED.
- `python tests_regression.py` exit 0, passed 146, failed 0, skipped 0, 22.5s, PASSED.

Protected artifact differences before restore: 10.
The Phase 9 preservation audit and several run reports were rewritten by their own test suites and then restored to the pre-run bytes.
The Phase 9 difference is consistent with the later normalizer keeping stored tables; the historical Phase 9 file was not replaced.
Browser tested: no.
Live OIDC: BLOCKED_EXTERNAL_CONFIGURATION.
Oncology table identities: UNASSESSED.
CSR status: REVIEW_REQUIRED.
Production reviewer submissions: disabled.

Untested categories include scanned PDFs, mixed scanned pages, DOCX ingestion, XLSX ingestion, encrypted PDFs, listings, figures, amendments, and therapeutic areas other than the synthetic examples.

Duplicate SAP text was accepted by the current package gate rather than rejected.
A missing footnotes field becomes an empty list on the normalized record. The stored table object was not given fabricated footnotes.

Next actions: configure a real OIDC provider and reviewer role, then repeat the review route in a browser. Add scanned, listing, figure, amendment, DOCX, and XLSX fixtures before claiming those inputs are supported.
