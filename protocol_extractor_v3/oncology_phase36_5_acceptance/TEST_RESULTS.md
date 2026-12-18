# Phase 36.5 test results

- `python tests_phase36_5_review.py` — PASS, passed 4, failed 0
- `python tests_phase36_4_coverage.py` — PASS, passed 8, failed 0
- `python tests_phase36_3_integrity.py` — PASS, passed 5, failed 0
- `python tests_phase36_2_quality.py` — PASS, passed 9, failed 0
- `python tests_phase36_1_repair.py` — PASS, passed 4, failed 0
- `python tests_phase9_gate.py` — PASS, passed 16, failed 0
- `python tests_phase10_table_integrity.py` — PASS, passed 12, failed 0. The first attempt failed because the isolated evidence copy had not been created. It passed after a copy of the production database was used.
- `python tests_phase11_provenance.py` — PASS, passed 2, failed 0
- `python tests_phase12_provenance.py` — PASS, passed 11, failed 0
- `python tests_phase13_identity_review.py` — PASS, passed 5, failed 0
- `python tests_phase14_reviewer_adjudication.py` — PASS, passed 6, failed 0
- `python tests_phase15_reviewer_authorization.py` — PASS, passed 4, failed 0
- `python tests_phase16_oidc_validation.py` — PASS, passed 4, failed 0
- `python tests_regression.py` — PASS, passed 137, failed 0
- `python tests_export_bridge.py` — PASS, passed 23, failed 0
- `python tests_csr_intelligence.py` — PASS, passed 18, failed 0
- `python tests_master_prompt.py` — PASS, passed 48, failed 0
- `python tests_csr_section_integrity.py` — PASS, passed 6, failed 0
- `python tests_frontmatter_direct.py` — PASS, passed 49, failed 0
- `tests_phase17_acceptance.py` through `tests_phase36_4_acceptance.py` — NOT_RUN. Those suites rewrite historical artifacts.
- `tests_frontmatter.py` — NOT_RUN. pytest is not installed.
- `fresh extract_pdf of synthetic_protocol.pdf` — TIMED_OUT after 600 seconds. Not retried.
- `browser document-review route` — NOT_COMPLETED. The isolated library server started and the browser reached the Streamlit shell. The review session did not render.
- `production OIDC login` — BLOCKED
- `qualified clinical review` — NOT_RUN

Combined software tests after the isolated-database rerun: 371 passed, 0 failed.
