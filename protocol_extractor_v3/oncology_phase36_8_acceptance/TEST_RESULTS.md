# Phase 36.8 test results

Working directory: `protocol_extractor_v2`. Interpreter: `python`. No model call. `extract_pdf` was not run.

| Command | Exit | Passed | Failed | Skipped | Artifacts modified |
|---|---:|---:|---:|---:|---|
| `python tests_phase36_8_partial.py` (first run, ambiguous SQL in the test) | 1 | 1 | 1 | 0 | none |
| `python tests_phase36_8_partial.py` (rerun after the test query was qualified) | 0 | 2 | 0 | 0 | read-only sqlite |
| `python tests_phase36_7_package.py` | 0 | 5 | 0 | 0 | read-only sqlite and text-layer reads of the three source PDFs; library check in a subprocess pointed at the isolated pipeline database |
| `python tests_phase36_5_review.py` | 0 | 4 | 0 | 0 | in-memory fixture ledger only |
| `python oncology_phase36_8_acceptance/_run_regression_subset.py` | 0 | 21 | 0 | 0 | calls `test_pkg_*` and `test_fill_template_*` only. `run_all()` was not used. Enforced-gate cases set `CSR_ENFORCE_STUDY_PACKAGE` for the call and clear it. Template path `TEMPLATE_UNUSED` is not the real CSR template. |

Recorded total after the corrected rerun: **32 passed, 0 failed**.

The first `tests_phase36_8_partial.py` failure was `sqlite3.OperationalError: ambiguous column name: status` inside the test. The application row was already `processing` with coverage 0. The rerun is the recorded result.

These tests do not measure extraction correctness. Page 3 has no transcript.

## Not run

Historical acceptance and compatibility suites were not run, including `tests_phase17_combined.py`, `tests_phase18_compatibility.py`, `tests_phase19_compatibility.py`, and `tests_phase26_acceptance.py` through `tests_phase36_6` acceptance scripts. Full `tests_regression.py` (`run_all`) was not run.

## Operational action outside the test commands

PID 51348 (`_run_mixed_pipeline.py`, child of the Phase 36.6 shell) was still running and was stopped so it could not commit a terminal document status. After the stop, the isolated row was still `processing`, coverage 0, `completed_at` null. No export file was added.
