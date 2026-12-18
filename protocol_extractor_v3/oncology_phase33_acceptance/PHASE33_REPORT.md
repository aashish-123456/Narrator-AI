# Phase 33 evidence-grounded draft population

Phase status: PARTIAL.

Synthetic study SYN-P33-8801. The drafts are deterministic source quotations, not model prose and not clinical approval. The oncology CSR remains REVIEW_REQUIRED. Final authorization remains blocked.

Heading tree: 75 headings. Parent links and more than one nesting depth were read from the template.
Drafts planned: 11. Drafts inserted: 11. Figures inserted: 0.
Section statuses: {"REVIEW_REQUIRED": 73, "FAILED_VALIDATION": 1, "NOT_APPLICABLE": 1}. POPULATED: 0.

Sections 9.1.1, 11.2, and 11.4 quote both ages and both source lineages, EV-P32-BASE and EV-P32-BASE2. Neither value is selected. Fixture approval did not persist.
Heading 12.2.2 carries the 40.0% adverse-event source. Heading 12.3 carries the 10.0% serious-event source. Those rates are not reconciled.
Heading 11.5.4 keeps its own non-applicability statement.
Headings without a source-backed draft were left empty. No filler paragraph was added.

Model calls: drafting gemma4:latest NOT_RUN. Extraction gemma4:31b EXECUTED. Text extraction status: PASS. Embeddings nomic-embed-text:latest NOT_RUN.
The template already contains one empty heading paragraph. The inventory skips it, and the populated file still has 75 non-empty headings.
Fresh export: PASS. PDF pages: 32.
Rerun skipped existing draft markers: 11.
Protected differences: 0. Template unchanged: True.
Authentication remains BLOCKED_NOT_CONFIGURED. Browser verification: NOT_RUN.

Checks:
- heading_count: True
- parent_link: True
- depths: True
- conflict_quotes_both: True
- conflict_not_chosen: True
- ae_scope: True
- sae_scope: True
- foreign_not_drafted: True
- zero_not_drafted: True
- na_scoped: True
- parent_not_copied: True
- gate: True
- draft_not_approved: True
- approval_blocked_9.1.1: True
- approval_blocked_11.2: True
- approval_blocked_11.4: True
- quality_open: True
- authorization_blocked: True
- sae_rejected_for_ae: True
- inserted_conflict: True
- inserted_ae: True
- inserted_sae: True
- heading_count_after_insert: True
- no_duplicate_draft: True
- rerun_idempotent: True
- foreign_absent_docx: True
- study_id_present: True
- pdf_reopened: True
- pdf_pages: 32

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
- `python tests_phase32_acceptance.py` — NOT_RUN. Would rewrite the Phase 32 report. Existing status PARTIAL.
- `python tests_frontmatter.py` — NOT_RUN. pytest is not installed.
- `python tests_post_extraction.py` — NOT_RUN. It writes the oncology post-extraction pilot directory.
