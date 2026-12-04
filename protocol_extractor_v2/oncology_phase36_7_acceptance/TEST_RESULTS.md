# Phase 36.7 test results

`pip_bridge.py` SHA-256 before and after: `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec` (65,545 bytes).

Template SHA-256: `c2434c646ca4441b06bb0735ead8d1a00e85da8d3fc3bf782dc8f0747875dd77`. Not modified.

## Ran

| Command | Exit | Result | Modified artifacts |
|---|---|---|---|
| `python tests_phase36_7_package.py` | 0 | 5 passed, 0 failed | No. Read the Phase 36.6 SQLite read-only. Did not call `extract_pdf`. |
| `python tests_phase36_5_review.py` | 0 | 4 passed, 0 failed | No production documents. |
| `python -c` runner for `test_pkg_*` and `test_fill_template_*` in `tests_regression.py` | 0 | 21 passed, 0 failed | No. Enforced export raises before Word writes a file. |

Combined focused result: **30 passed, 0 failed**.

The package test covers the real CAD, TLF, and Common Warts SAP files. The SAP is `FOREIGN` with study id `A-101-WART-303`. The TLF is `FOREIGN`. `can_generate()` is false. With `CSR_ENFORCE_STUDY_PACKAGE=1`, `fill_template` raises `StudyPackageBlocked`.

## Not run

| Suite | Reason |
|---|---|
| `tests_phase36_6` acceptance runner | No separate acceptance runner was left; Phase 36.6 artifacts were not overwritten. |
| `tests_phase36_5_acceptance.py` and earlier phase acceptance runners | They write their own acceptance directories. |
| `tests_phase17_combined.py`, `tests_phase18_compatibility.py`, `tests_phase19_compatibility.py` | Historical suites can mutate stores. |
| `tests_export_bridge.py` | Can write a synthetic study into an evidence store. |
| Full `python tests_regression.py` | The package and export-gate functions were run. The rest of the 137-test file was not rerun in this phase. |
| Fresh `extract_pdf` of the 60-page protocol | Not rerun. The partial database was inspected instead. |

`extract_pdf` and `pip_bridge.py` were not edited. The only product change is the study-id label pattern in `study_package_gate.py`, so `Protocol: A-101-WART-303` is read as an identifier. No study name is hard-coded.
