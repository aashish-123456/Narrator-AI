# Phase 34 source discovery and heading population

Phase status: PARTIAL.

Synthetic study SYN-P34-8801. These drafts are not clinical validation. The oncology CSR remains REVIEW_REQUIRED. Final authorization remains blocked. POPULATED remains 0.

## Why Phase 33 left 64 headings empty

The Phase 33 drafter only wrote headings 9.1.1, 11.2, 11.4, 11.5, 11.5.4, 12.1, 12.2.2, 12.3, 12.4, 12.5, and 12.6. The fixture had result tables for those sections and no protocol or SAP passage for the others. Empty was therefore an allow-list and missing-source result. It was not a finding that every other heading had been searched and found unsupported.

## This run

Sources inventoried: 6. Parsed or structured sources include the protocol passages, SAP passages, result tables, and disposition CSV. The deviations file is FAILED and was not read as an empty document. The foreign file is not eligible.
Drafts: 27. Inserted: 27. Diagnostic counts: {"SOURCE_NOT_PROVIDED": 21, "MAPPING_REQUIRES_REVIEW": 23, "CONTENT_READY_FOR_DRAFT": 23, "CONFLICT_REQUIRES_REVIEW": 3, "EXTRACTION_INCOMPLETE": 1, "EXPLICITLY_NOT_APPLICABLE": 1, "DEPENDENCY_NOT_READY": 3}.
Every heading has one diagnostic reason. Conclusions in 11.5.6, 12.7, and 13 stay dependency-blocked while the age conflict is open.
Ages 64 and 70 remain unresolved in 9.1.1, 11.2, and 11.4. The 40.0% and 10.0% rates stay on their own sources.
Extraction: PASS. Model call: EXECUTED. LLM calls: 4. Drafting gemma4:latest: NOT_RUN. Embeddings: NOT_RUN.
Fresh PDF pages: 32.
Protected differences: 0. Template unchanged: True.
Browser verification: NOT_RUN. Authentication: BLOCKED_NOT_CONFIGURED.
Excel files were not tested. CSV parsing was tested. PDF extraction uses the existing extract_pdf path.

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
- `python tests_phase33_acceptance.py` — NOT_RUN. Would rewrite the Phase 33 report. Existing status PARTIAL.
- `python tests_frontmatter.py` — NOT_RUN. pytest is not installed.
- `python tests_post_extraction.py` — NOT_RUN. It writes the oncology post-extraction pilot directory.
