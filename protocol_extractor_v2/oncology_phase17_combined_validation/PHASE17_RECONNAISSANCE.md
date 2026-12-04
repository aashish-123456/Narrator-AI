# Phase 17 reconnaissance

The application under test is `protocol_extractor_v2`. Extraction is PDF-oriented through the existing pipeline. Study isolation is `study_package_gate.assess_package`. Normalization is `csr_post_extraction.normalize_evidence`. Section eligibility is `csr_phase9_gate.evaluate_heading`. Review authorization is `csr_phase15_reviewer_authorization.persist_mapping`.

Phase 6 through Phase 16 artifact directories were present. The Phase 6 DOCX, population map, and report were hashed before the run. There is no separate `tests_phase6.py`. The repository regression command is `python tests_regression.py`. Phase 9–11 commands are `python tests_phase9_gate.py`, `python tests_phase10_table_integrity.py`, and `python tests_phase11_provenance.py`.

Those suites rewrite their own output directories. Bytes that differed from the pre-run baseline were restored from the backup taken before the run.

OIDC remains BLOCKED_EXTERNAL_CONFIGURATION. No browser session was started. The oncology PDF was not re-extracted.
