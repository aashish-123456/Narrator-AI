# Phase 31 test results

Command: `python tests_phase31_acceptance.py`

## Engine checks
- headings: True
- age_conflict_open: True
- both_age_sources: True
- ae_not_sae: True
- sae_only: True
- death: True
- exposure: True
- labs: True
- vitals: True
- foreign_absent: True
- zero_absent: True
- na_scoped: True
- gates_hold: True
- not_ready: True
- population_flag: True
- sae_only_rejected: True

## Scenarios
- Stale decision persisted: False (STALE_DECISION)
- Tamper detected: True
- Deleted event detected: True
- Typed name persisted: False (BLOCKED_NOT_CONFIGURED)
- Unsupported claim detected: True
- Duplicate table detected: True
- Score bypasses gates: False

## Suites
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
- `python tests_frontmatter.py` — NOT_RUN. pytest is not installed.
- `python tests_post_extraction.py` — NOT_RUN. It writes the oncology post-extraction pilot directory.
