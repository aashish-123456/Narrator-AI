# Phase 27 acceptance

Phase status: FAIL.

This is a synthetic study, SYN-P27-8801. The oncology CSR remains REVIEW_REQUIRED. Document generation is not clinical approval.

Template headings discovered: 75.
Sections assessed: 0.
Status counts: {}.
not computed.
Blocked for missing evidence: 0.
Model calls completed: 0.
Population gate: accepted_for_population stayed false for every assessed section.

extract_pdf recovered the synthetic study identifier and the observed rate: True.
Text model gemma4:latest completion metadata: False. Vision identifier gemma4:31b remains uninstalled.
Export status: BLOCKED. Table placement: BLOCKED. Template unchanged: True.
DOCX reopened: None. PDF reopened: None. PDF pages: None.

Protected file changes: 0.
Historical Phase 17 sqlite hash matches the current file: True.
Byte-level backup: UNAVAILABLE. The historical hash was not replaced.

Files changed:
- protocol_extractor_v2/csr_template_inventory.py: read-only heading inventory from the Word template.
- protocol_extractor_v2/csr_full_template.py: section assessment over the existing assembly path. The model is called only for a ready, unduplicated evidence packet.
- protocol_extractor_v2/tests_phase27_acceptance.py: synthetic full-template acceptance run.

The extraction module extract_pdf was not rewritten.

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
- `python tests_frontmatter.py` status NOT_RUN. Not selected.
- `python tests_post_extraction.py` status NOT_RUN. It writes the oncology post-extraction pilot directory.
