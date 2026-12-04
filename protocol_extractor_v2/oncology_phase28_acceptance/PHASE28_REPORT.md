# Phase 28 acceptance

Phase status: FAIL.

Synthetic study SYN-P28-8801. The oncology CSR remains REVIEW_REQUIRED. No reviewer approval was recorded. A model candidate is not population approval.

Template headings: 0. Sections assessed: 0. Order preserved: False.
Status counts: {}.
POPULATED: 0. BLOCKED_MISSING_EVIDENCE: 0.
Population gate passed for any section: False.
Heading 11.5 selected evidence: None. Match: None.

Text extraction model: nvidia/nemotron-3.5-super-vl-120b-a12b. Recovered synthetic tables: True.
Drafting model: gemma4:latest. Installed: False. Calls completed: 0.
Vision model: gemma4:31b. Installed: True. Result: WRONG_MODEL. Local calls: 1. Endpoint: https://integrate.api.nvidia.com.

Export status: BLOCKED. Table placement: BLOCKED. Template unchanged: True.
DOCX reopened: None. PDF reopened: None. PDF pages: None.
Foreign evidence absent: None. Baseline ages both present: None.

Protected file changes: 0.
Historical Phase 17 sqlite hash matches the current file: True.
Byte-level backup: UNAVAILABLE. The historical hash was not replaced.

Files changed:
- protocol_extractor_v2/csr_heading_match.py: compact heading match and percentage check.
- protocol_extractor_v2/csr_full_template.py: retrieval uses the matched heading key and records the population decision.
- protocol_extractor_v2/tests_phase28_acceptance.py: synthetic acceptance run.
- pip-platform/apps/api/pip_api/adapters/llm.py: local extraction uses native chat with thinking off.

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
- `python tests_frontmatter.py` status NOT_RUN. Not selected.
- `python tests_post_extraction.py` status NOT_RUN. It writes the oncology post-extraction pilot directory.
