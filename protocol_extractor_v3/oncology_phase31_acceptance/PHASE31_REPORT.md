# Phase 31 quality and validation

Phase status: PARTIAL.

Synthetic study SYN-P31-8801. These results are not clinical validation. The oncology CSR remains REVIEW_REQUIRED. The engine did not grant clinical approval and did not set `accepted_for_population`.

Overall engine status: REVIEW_REQUIRED. Submission-ready: false.

Section statuses: {"REVIEW_REQUIRED": 73, "FAILED_VALIDATION": 1, "NOT_APPLICABLE": 1}.

## Implemented and tested

- Quality findings for all 75 headings, including coverage, traceability, the open 64-versus-70 conflict, domain selection, and review provenance.
- Foreign study `SYN-OTHER-9999` was not selected.
- General adverse-event heading 12.2 kept `EV-P31-AE`. Serious-event heading 12.3 kept `EV-P31-SAE`.
- Heading 11.5.4 stayed `NOT_APPLICABLE` for its own source statement.
- A stale presented hash was rejected and the prior fixture decision remained.
- An altered rationale and a deleted event failed audit verification.
- A typed name was not stored as an authenticated decision.
- Quality scoring left population and final authorization false.
- Duplicate table identity inside one location was detected. A second location was kept.

## Implemented but not fully tested

- The Review page renders the quality dashboard from session state. Browser verification: NOT_RUN.

## Not run

- CSR drafting `gemma4:latest`: NOT_RUN.
- Extraction `gemma4:31b`: NOT_RUN.
- Embeddings `nomic-embed-text:latest`: NOT_RUN.
- DOCX/PDF generation: NOT_RUN. No new export was produced in this phase.
- Production OIDC: BLOCKED_NOT_CONFIGURED. Authenticated production decisions: 0.

## Partial

- Source tables do not define an analysis population, visit window, or assessment date. The 40.0% and 10.0% rates were checked against their own fractions and were not reconciled with each other.
- Authentication and a byte-level backup remain outstanding.
- The request text for the production database hash omits one character from the measured hash. The measured hash matches the Phase 30 record and does not match the Phase 17 hash. The historical hash was not replaced. A hash is not a byte-level backup.

Protected differences: 0.
Measured sqlite: e3c7fdf610eed8a97bacc4927952b5ce2074e59f623facc2bc3ef953c6ff68b1.
Template unchanged: True.

Engine checks passed: True.

Files changed:
- protocol_extractor_v2/csr_quality_engine.py
- protocol_extractor_v2/pdf_extractor_ui.py
- protocol_extractor_v2/tests_phase31_acceptance.py

extract_pdf was not rewritten.

Suites:
- `python tests_phase9_gate.py` — PASS, exit 0, passed 16, failed 0
- `python tests_phase10_table_integrity.py` — PASS, exit 0, passed 12, failed 0
- `python tests_phase11_provenance.py` — PASS, exit 0, passed 2, failed 0
- `python tests_phase12_provenance.py` — PASS, exit 0, passed 11, failed 0
- `python tests_phase13_identity_review.py` — PASS, exit 0, passed 5, failed 0
- `python tests_phase14_reviewer_adjudication.py` — PASS, exit 0, passed 6, failed 0
- `python tests_phase15_reviewer_authorization.py` — PASS, exit 0, passed 4, failed 0
- `python tests_phase16_oidc_validation.py` — PASS, exit 0, passed 4, failed 0
- `python tests_regression.py` — PASS, exit 0, passed 137, failed 0
- `python tests_export_bridge.py` — PASS, exit 0, passed 23, failed 0
- `python tests_csr_intelligence.py` — PASS, exit 0, passed 18, failed 0
- `python tests_master_prompt.py` — PASS, exit 0, passed 48, failed 0
- `python tests_csr_section_integrity.py` — PASS, exit 0, passed 6, failed 0
- `python tests_phase17_combined.py` — NOT_RUN. Would rewrite Phase 17 reports.
- `python tests_phase18_compatibility.py` — NOT_RUN. Would rewrite Phase 18 reports.
- `python tests_phase19_compatibility.py` — NOT_RUN. Exits on the historical sqlite mismatch.
- `python tests_phase20_compatibility.py` — NOT_RUN. Would rewrite Phase 20 reports.
- `python tests_phase21_acceptance.py` — NOT_RUN. Would rewrite Phase 21 reports.
- `python tests_phase22_acceptance.py` — NOT_RUN. Would rewrite Phase 22 reports.
- `python tests_phase23_acceptance.py` — NOT_RUN. Would rewrite Phase 23 reports.
- `python tests_phase24_acceptance.py` — NOT_RUN. Would rewrite Phase 24 reports.
- `python tests_phase25_acceptance.py` — NOT_RUN. Would rewrite Phase 25 reports.
- `python tests_phase26_acceptance.py` — NOT_RUN. Would rewrite the Phase 26 report. Existing status PASS.
- `python tests_phase27_acceptance.py` — NOT_RUN. Would rewrite the Phase 27 report. Existing status PARTIAL.
- `python tests_phase28_acceptance.py` — NOT_RUN. Would rewrite the Phase 28 report. Existing status PARTIAL.
- `python tests_phase29_acceptance.py` — NOT_RUN. Would rewrite the Phase 29 report. Existing status PARTIAL.
- `python tests_phase30_acceptance.py` — NOT_RUN. Would rewrite the Phase 30 report. Existing status PARTIAL.
- `python tests_frontmatter.py` — NOT_RUN. pytest is not installed.
- `python tests_post_extraction.py` — NOT_RUN. It writes the oncology post-extraction pilot directory.
