# Phase 26 acceptance

Phase status: FAIL.

The oncology CSR remains REVIEW_REQUIRED. This run did not generate a complete CSR.

Protected file changes: 0.
Historical Phase 17 sqlite hash matches the current file: True.
Byte-level backup: UNAVAILABLE. The historical hash was not replaced.

Text model selected from runtime metadata: gemma3:12b.
Configured vision identifier gemma4:31b installed: True.
extract_pdf recovered the synthetic study identifier and rate: True.
Assembly status: CANDIDATE. Model identifier: gemma3:12b. Completed: True. Accepted for population: False.
Export draft found: False. Table placement: PASS. Template unchanged: True.

Files changed:
- pip-platform/apps/api/pip_api/adapters/llm.py: exact installed-identifier check, and a native local chat path when assembly requests JSON without thinking.
- protocol_extractor_v2/csr_reasoning.py: exact installed-identifier check.
- protocol_extractor_v2/csr_local_assembly.py: local OllamaProvider.complete client.
- protocol_extractor_v2/csr_post_extraction.py: use that client when the assembly flag is on and no caller client is supplied.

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
- `python tests_frontmatter.py` status NOT_RUN. Not selected.
- `python tests_post_extraction.py` status NOT_RUN. It writes the oncology post-extraction pilot directory.
