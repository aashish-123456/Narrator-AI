# Phase 32 end-to-end acceptance

Phase status: PARTIAL.

Synthetic study SYN-P32-8801. This is not clinical validation and not a submission package. The oncology CSR remains REVIEW_REQUIRED. Final CSR authorization is BLOCKED.

Section statuses: {"REVIEW_REQUIRED": 74, "NOT_APPLICABLE": 1}.

Critical age findings remain open for 9.1.1, 11.2, and 11.4. Both source ids stay attached. Neither age was selected. Fixture approval of those sections did not persist.

## Workflow

- Load synthetic study: PASS (75 headings).
- Extraction: PASS. Model call: NOT_RUN. Configured extraction id: gemma4:31b. Base URL: http://127.0.0.1:11434. LLM calls: 0.
- Evidence retrieval: PASS.
- Quality engine: PASS (REVIEW_REQUIRED).
- Review and audit: PASS. Fixture events: 3. Authenticated events: 0.
- Population gate: PASS. POPULATED: 0.
- Fresh DOCX/PDF: PASS. Pages: 31. Headings: 75. Tables: 29.
- Browser: NOT_RUN.
- Authentication: BLOCKED_NOT_CONFIGURED.
- Backup: NOT_VERIFIED for the current production database. A historical Phase 17 sqlite image matches the Phase 17 hash and does not match the current file.
- Drafting model gemma4:latest: NOT_RUN.
- Embeddings nomic-embed-text:latest: NOT_RUN.

## Release gate

| Gate | Status |
| --- | --- |
| Technical extraction | PASS |
| Evidence retrieval | PASS |
| Clinical validation | BLOCKED |
| Section-level review | PARTIAL |
| Population eligibility | BLOCKED |
| DOCX/PDF export integrity | PASS |
| Browser/UI verification | NOT_RUN |
| Production authentication | BLOCKED_NOT_CONFIGURED |
| Database and backup integrity | NOT_VERIFIED |
| Final CSR authorization | BLOCKED |

Protected differences: 0.
Measured sqlite: e3c7fdf610eed8a97bacc4927952b5ce2074e59f623facc2bc3ef953c6ff68b1.
Template unchanged: True.

The next action is an authorized reviewer decision on the two baseline sources, production OIDC configuration, a verified byte-level backup, and a real browser pass of the Review page. None of those were simulated.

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
- `python tests_phase31_acceptance.py` — NOT_RUN. Would rewrite the Phase 31 report. Existing status PARTIAL.
- `python tests_frontmatter.py` — NOT_RUN. pytest is not installed.
- `python tests_post_extraction.py` — NOT_RUN. It writes the oncology post-extraction pilot directory.
