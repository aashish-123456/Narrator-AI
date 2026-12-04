# Phase 36.6 test results

Focused software tests this phase: **30 passed, 0 failed**.

| Suite | Result | Note |
|---|---|---|
| tests_phase36_5_review.py | 4 passed | Loaded-document review, AE/SAE separation, fail-closed gate, foreign study |
| tests_phase36_4_coverage.py | 8 passed | Coverage stages, eligibility, fail-closed review |
| tests_phase36_3_integrity.py | 5 passed | Placeholder zeros, diagnostics, ethics boilerplate |
| tests_phase36_2_quality.py | 9 passed | Title date, neurology sponsor, planned-N conflict, AE/SAE placement |
| tests_phase36_1_repair.py | 4 passed | map_evidence adapter, semantic idempotency |

`pip_bridge.py` SHA-256 before and after: `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec`.

Production `csr_evidence.sqlite` was copied to `regression_outputs/phase36_6_evidence_copy.sqlite` for isolated runs. The production file was not used as a writable target.

## Skipped suites

These historical or mutating suites were not run:

| Suite | Reason |
|---|---|
| tests_phase36_5_acceptance.py | Writes Phase 36.5 artifacts. Would overwrite that directory. |
| tests_phase36_4_acceptance.py | Writes Phase 36.4 artifacts. |
| tests_phase36_3_acceptance.py | Writes Phase 36.3 artifacts. |
| tests_phase36_2_acceptance.py | Writes Phase 36.2 artifacts. |
| tests_phase36_acceptance.py | Writes Phase 36 artifacts. |
| tests_phase30_acceptance.py through tests_phase35_acceptance.py | Historical acceptance; mutate their output directories. |
| tests_phase17_combined.py | Restores or touches historical sqlite. |
| tests_phase18_compatibility.py | Historical compatibility; not isolated. |
| tests_phase19_compatibility.py | Previously wrote STUDY-1 into production sqlite. |
| tests_export_bridge.py | Previously prepared synthetic STUDY-1 against the evidence store. Not pointed at production this phase; still skipped because the suite can mutate a store. |
| tests_regression.py, tests_csr_intelligence.py, tests_master_prompt.py, tests_csr_section_integrity.py, tests_frontmatter_direct.py, phases 9–16 | Safe in prior phases. Not re-run in this recovery turn after the CAD extract timeout. Recorded as NOT_RUN, not as failed. |

## Browser and extraction

- Isolated Streamlit at `http://127.0.0.1:8767` hydrated and showed Study Library, Studio, Review, CSR Composer, and Intake.
- Fresh `extract_pdf` of `coronary artery disease.pdf` was stopped after `LLM call failed (ollama): timed out`.
- `Tables and figures.pdf` and `SAP_002(Common Warts).pdf` were not extracted.
- Browser file-picker upload was not executed. CDP cannot set filesystem file inputs.

OIDC remains `BLOCKED`. Clinical review was not performed.
