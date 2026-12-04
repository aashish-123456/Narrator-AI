# Phase 29 readiness assessment

Phase status: FAIL.

Synthetic study SYN-P29-8801. The oncology CSR remains REVIEW_REQUIRED. Technical execution is separate from clinical approval.

Retrieval correctness: False. General adverse-event headings did not select the SAE-only table: False. Serious-adverse-event headings kept the SAE table distinct: False.
Text extraction: True. Model: nvidia/nemotron-3.5-super-vl-120b-a12b.
Vision extraction: WRONG_MODEL. Direct local call marker present: False. Extracted page text contains the marker: True.
Population gate: accepted_for_population for any section: False. Reviewer approval: False.
DOCX/PDF export: BLOCKED. Table placement: BLOCKED. Template unchanged: True.
Section coverage: 0 of 0. Order preserved: False. Status counts: {}.
Regression testing: suite failure: True.
Production data and template integrity: protected differences 0. Current sqlite hash matches Phase 17: True.
Backup status: UNAVAILABLE. The historical hash was not replaced.
Clinical review and approval: none. POPULATED: 0.

Heading 11.5 selected: None. Match: None.
Drafting model: gemma4:latest. Installed: False. Calls completed: 0.
Embedding model configured separately: nomic-embed-text:latest. Installed: True. It is not the CSR retrieval model.
Foreign evidence absent from the export: None. Baseline conflict retained: None. Adverse and serious rates both present: None.
PDF pages: None.

Files changed:
- protocol_extractor_v2/csr_post_extraction.py: section evidence labels reject an SAE-only table from a general adverse-event heading.
- protocol_extractor_v2/csr_full_template.py: an explicit non-applicability record is recorded and is not approval.
- protocol_extractor_v2/tests_phase29_acceptance.py: synthetic readiness run.

extract_pdf was not rewritten.

Suites:
- `python tests_phase9_gate.py` status FAIL, exit 1, passed 15, failed 1
- `python tests_phase10_table_integrity.py` status NOT_RUN
- `python tests_phase11_provenance.py` status NOT_RUN
- `python tests_phase12_provenance.py` status NOT_RUN
- `python tests_phase13_identity_review.py` status NOT_RUN
- `python tests_phase14_reviewer_adjudication.py` status NOT_RUN
- `python tests_phase15_reviewer_authorization.py` status NOT_RUN
- `python tests_phase16_oidc_validation.py` status NOT_RUN
- `python tests_regression.py` status NOT_RUN
- `python tests_export_bridge.py` status NOT_RUN
- `python tests_csr_intelligence.py` status NOT_RUN
- `python tests_master_prompt.py` status NOT_RUN
- `python tests_csr_section_integrity.py` status NOT_RUN
- `python tests_phase17_combined.py` status NOT_RUN. Would rewrite Phase 17 reports.
- `python tests_phase18_compatibility.py` status NOT_RUN. Would rewrite Phase 18 reports.
- `python tests_phase19_compatibility.py` status NOT_RUN. Exits on the historical sqlite mismatch.
- `python tests_phase20_compatibility.py` status NOT_RUN. Would rewrite Phase 20 reports.
- `python tests_phase21_acceptance.py` status NOT_RUN. Would rewrite Phase 21 reports.
- `python tests_phase22_acceptance.py` status NOT_RUN. Would rewrite Phase 22 reports.
- `python tests_phase23_acceptance.py` status NOT_RUN. Would rewrite Phase 23 reports.
- `python tests_phase24_acceptance.py` status NOT_RUN. Would rewrite Phase 24 reports.
- `python tests_phase25_acceptance.py` status NOT_RUN. Would rewrite Phase 25 reports.
- `python tests_phase26_acceptance.py` status NOT_RUN. Would rewrite the Phase 26 acceptance report. The existing report status is PASS.
- `python tests_phase27_acceptance.py` status NOT_RUN. Would rewrite the Phase 27 acceptance report. The existing report status is PARTIAL.
- `python tests_phase28_acceptance.py` status NOT_RUN. Would rewrite the Phase 28 acceptance report. The existing report status is PARTIAL.
- `python tests_frontmatter.py` status NOT_RUN. Not selected.
- `python tests_post_extraction.py` status NOT_RUN. It writes the oncology post-extraction pilot directory.
