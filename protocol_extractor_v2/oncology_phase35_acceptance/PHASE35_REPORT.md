# Phase 35 content intelligence

Phase status: PARTIAL.

Synthetic study SYN-P35-8801. This run is not clinical validation. The oncology CSR remains REVIEW_REQUIRED. Final authorization remains blocked. POPULATED remains 0.

## Phase 34 diagnostic reconciliation

The Phase 34 primary categories already summed to 75. Subtracting only CONTENT_READY_FOR_DRAFT (23) left 52. That 52 included 3 conflict drafts and 1 not-applicable draft. Headings without a candidate were 48. Primary diagnostics are mutually exclusive. Draft presence is a separate stage, so a conflict draft is not counted as an empty heading.

75 primary diagnostics sum to the heading inventory. Excluding only CONTENT_READY_FOR_DRAFT (23) leaves 52. 4 of those are conflict or not-applicable drafts. Headings without a candidate are 48.

## This run

Sources inventoried: 7. Deviations text-layer fallback: PASS. Blank data-quality file: FAILED (The text layer is empty. This is not evidence of zero events.).
The Phase 34 deviations failure was a fixture status. No deviations PDF was opened in that run, and the zero-deviation sentence was not drafted. This run opened a text PDF and did not create a zero-deviation statement.
Drafts: 29. Narrative inserted: 29. Tables: 10. Figures discovered: 2. Figures inserted: 2.
Primary counts: {"SOURCE_NOT_PROVIDED": 20, "MAPPING_REQUIRES_REVIEW": 22, "DRAFT_READY_FOR_REVIEW": 25, "CONFLICT_REQUIRES_REVIEW": 3, "EXTRACTION_INCOMPLETE": 1, "EXPLICITLY_NOT_APPLICABLE": 1, "DEPENDENCY_NOT_READY": 3}.
Ages 64 and 70 remain unresolved in 9.1.1, 11.2, and 11.4. AE 40.0% stays on EV-P35-AE. SAE 10.0% stays on EV-P35-SAE. Foreign 99.0% stays out.
Drafting model: EXECUTED. Returned model: gemma4:latest. Calls: 1. Responses used: 25. Unused replies stayed deterministic and are not described as model narrative.
Extraction: PASS. Model call: EXECUTED. LLM calls: 4. Embeddings: NOT_RUN.
Fresh PDF pages: 34.
Protected differences: 0. Template unchanged: True.
Browser verification: NOT_RUN. Authentication: BLOCKED_NOT_CONFIGURED.
Excel files were not tested. CSV parsing was tested. PDF text fallback does not replace extract_pdf.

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
- `python tests_phase19_compatibility.py` — NOT_RUN. Would rewrite Phase 19 reports and can write STUDY-1 into the evidence database.
- `python tests_phase20_compatibility.py` — NOT_RUN. Would rewrite Phase 20 reports.
- `python tests_phase21_acceptance.py` — NOT_RUN. Would rewrite Phase 21 reports.
- `python tests_phase22_acceptance.py` — NOT_RUN. Would rewrite Phase 22 reports.
- `python tests_phase23_acceptance.py` — NOT_RUN. Would rewrite Phase 23 reports.
- `python tests_phase24_acceptance.py` — NOT_RUN. Would rewrite Phase 24 reports.
- `python tests_phase25_acceptance.py` — NOT_RUN. Would rewrite Phase 25 reports.
- `python tests_phase26_acceptance.py` — NOT_RUN. Would rewrite Phase 26 reports.
- `python tests_phase27_acceptance.py` — NOT_RUN. Would rewrite Phase 27 reports.
- `python tests_phase28_acceptance.py` — NOT_RUN. Would rewrite Phase 28 reports.
- `python tests_phase29_acceptance.py` — NOT_RUN. Would rewrite Phase 29 reports.
- `python tests_phase30_acceptance.py` — NOT_RUN. Would rewrite the Phase 30 report.
- `python tests_phase31_acceptance.py` — NOT_RUN. Would rewrite the Phase 31 report.
- `python tests_phase32_acceptance.py` — NOT_RUN. Would rewrite the Phase 32 report.
- `python tests_phase33_acceptance.py` — NOT_RUN. Would rewrite the Phase 33 report.
- `python tests_phase34_acceptance.py` — NOT_RUN. Would rewrite the Phase 34 report. Existing status PARTIAL.
- `python tests_frontmatter.py` — NOT_RUN. pytest is not installed.
- `python tests_post_extraction.py` — NOT_RUN. It writes the oncology post-extraction pilot directory.
