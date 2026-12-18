# Phase 24 acceptance

Phase status: FAIL.

This is not a full pass. The oncology CSR remains REVIEW_REQUIRED and was not rewritten.

Protected file changes during this run: 0.
Historical Phase 17 sqlite hash matches the current file: True.
Byte-level restoration: UNVERIFIABLE. The historical hash was not replaced.

Boundaries:
- Text-layer extract_pdf: PASS (RETURNED). Marker recovered: True. Rate recovered: True. Model invocation attempted: False. Completed: False.
- Vision fixture: PASS. Configured model: gemma4:31b.
- Local routing guard: PASS. Local daemon TCP reachable: True. No prompt was sent by the guard test.
- Table placement unit: PASS. Export table status: PASS. Structural: PASS. Content: PASS.
- Local assembly: BLOCKED. OCR: BLOCKED. Browser and OIDC: BLOCKED_NOT_CONFIGURED.

Phase 17 recorded csr_evidence.sqlite as 0d5113239bfec2a03d6565e0dd4e33be9b8955c7893d520c14f82dea6bc436f2. Phase 19 wrote synthetic package STUDY-1 and those rows were later deleted. No byte backup exists. The historical hash was not replaced.

Suites:
- `python tests_phase9_gate.py` status FAIL, exit 1, passed 15, failed 1
- `python tests_phase10_table_integrity.py` status PASS, exit 0, passed 12, failed 0
- `python tests_phase11_provenance.py` status PASS, exit 0, passed 2, failed 0
- `python tests_phase12_provenance.py` status PASS, exit 0, passed 11, failed 0
- `python tests_phase13_identity_review.py` status PASS, exit 0, passed 5, failed 0
- `python tests_phase14_reviewer_adjudication.py` status PASS, exit 0, passed 6, failed 0
- `python tests_phase15_reviewer_authorization.py` status PASS, exit 0, passed 4, failed 0
- `python tests_phase16_oidc_validation.py` status PASS, exit 0, passed 4, failed 0
- `python tests_regression.py` status PASS, exit 0, passed 146, failed 0
- `python tests_export_bridge.py` status FAIL, exit 1, passed 22, failed 1
- `python tests_csr_intelligence.py` status PASS, exit 0, passed 18, failed 0
- `python tests_master_prompt.py` status PASS, exit 0, passed 48, failed 0
- `python tests_csr_section_integrity.py` status PASS, exit 0, passed 6, failed 0
- `python tests_phase17_combined.py` status NOT_RUN. Output directory is fixed and would rewrite Phase 17 reports.
- `python tests_phase18_compatibility.py` status NOT_RUN. Output directory is fixed and would rewrite Phase 18 reports.
- `python tests_phase19_compatibility.py` status NOT_RUN. Output directory is fixed and it exits on the historical sqlite mismatch.
- `python tests_phase20_compatibility.py` status NOT_RUN. Output directory is fixed and would rewrite Phase 20 reports.
- `python tests_phase21_acceptance.py` status NOT_RUN. Output directory is fixed and would rewrite Phase 21 reports.
- `python tests_phase22_acceptance.py` status NOT_RUN. Output directory is fixed and would rewrite Phase 22 reports.
- `python tests_phase23_acceptance.py` status NOT_RUN. Output directory is fixed and would rewrite Phase 23 reports.
- `python tests_frontmatter.py` status NOT_RUN. Not selected.
- `python tests_post_extraction.py` status NOT_RUN. It writes the oncology post-extraction pilot directory.
