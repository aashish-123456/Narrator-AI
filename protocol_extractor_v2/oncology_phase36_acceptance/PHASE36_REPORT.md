# Phase 36 generic cross-study CSR platform

Phase status: PARTIAL.

Three synthetic therapeutic areas were tested: Cardiology, Neurology and Oncology. This is an engineering smoke test, not clinical validation, universal compatibility, production-readiness certification or submission readiness.

All 75 template headings were assessed for every study. The original template, protected historical artifacts and production evidence database were unchanged. POPULATED remains 0. Final authorization remains blocked.

## Outcomes

- Local formats exercised: PDF, DOCX, XLSX, CSV and PNG. The PNG was inventoried as an image; OCR was NOT_RUN.
- Title-page identity and study title rendered for all three studies. The missing Neurology sponsor remains a review item.
- Synopsis identity, objectives and methods were rendered from verified fields. Missing Neurology analysed results remain explicit.
- Study-specific abbreviation records were generated from same-study evidence and filtered to terms used in the report.
- Three table candidates retained distinct logical heading, summary, caption, provenance, section and validation fields. Two validated tables rendered; the Neurology table was blocked because its results source was missing.
- One source-derived disposition figure and one record-generated count figure were mapped, inserted, reopened and traced. No unsupported statistical figure was generated.
- Cardiology age values 64 and 70 remain unresolved. AE 40.0% and SAE 10.0% retain separate evidence. SYN-OTHER-9999 and 99.0% remain excluded. The deviation statement remains 1 of 20. The empty 9.6 source remains an extraction failure, not a zero-event statement. Section 11.5.4 remains scoped non-applicability.
- Extraction regression: PASS; model gemma4:31b; local endpoint http://127.0.0.1:11434; calls 0. The extracted study id, objective and page count matched independent PDF text expectations.
- Drafting gemma4:latest: NOT_RUN in Phase 36 (independently exercised in Phase 35). Embeddings nomic-embed-text:latest: NOT_RUN. No model substitution occurred.
- Browser verification: NOT_RUN. OIDC: BLOCKED_NOT_CONFIGURED. Qualified clinical review: NOT_RUN.

Fresh outputs:
- `synthetic_runs\SYN-P36-CARD-1001\phase36_syn-p36-card-1001.docx` and `synthetic_runs\SYN-P36-CARD-1001\phase36_syn-p36-card-1001.pdf`
- `synthetic_runs\SYN-P36-NEURO-2001\phase36_syn-p36-neuro-2001.docx` and `synthetic_runs\SYN-P36-NEURO-2001\phase36_syn-p36-neuro-2001.pdf`
- `synthetic_runs\SYN-P36-ONC-3001\phase36_syn-p36-onc-3001.docx` and `synthetic_runs\SYN-P36-ONC-3001\phase36_syn-p36-onc-3001.pdf`

Protected differences: 0. Template unchanged: True.

Suites:
- `python tests_phase36_1_repair.py` — PASS, exit 0, passed 4, failed 0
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
- `python tests_frontmatter_direct.py` — PASS, exit 0, passed 49, failed 0
- `python tests_phase17_acceptance.py` — NOT_RUN. Would rewrite historical Phase 17 artifacts.
- `python tests_phase18_compatibility.py` — NOT_RUN. Would rewrite historical Phase 18 artifacts.
- `python tests_phase19_compatibility.py` — NOT_RUN. Would rewrite historical Phase 19 artifacts.
- `python tests_phase20_compatibility.py` — NOT_RUN. Would rewrite historical Phase 20 artifacts.
- `python tests_phase21_acceptance.py` — NOT_RUN. Would rewrite historical Phase 21 artifacts.
- `python tests_phase22_acceptance.py` — NOT_RUN. Would rewrite historical Phase 22 artifacts.
- `python tests_phase23_acceptance.py` — NOT_RUN. Would rewrite historical Phase 23 artifacts.
- `python tests_phase24_acceptance.py` — NOT_RUN. Would rewrite historical Phase 24 artifacts.
- `python tests_phase25_acceptance.py` — NOT_RUN. Would rewrite historical Phase 25 artifacts.
- `python tests_phase26_acceptance.py` — NOT_RUN. Would rewrite historical Phase 26 artifacts.
- `python tests_phase27_acceptance.py` — NOT_RUN. Would rewrite historical Phase 27 artifacts.
- `python tests_phase28_acceptance.py` — NOT_RUN. Would rewrite historical Phase 28 artifacts.
- `python tests_phase29_acceptance.py` — NOT_RUN. Would rewrite historical Phase 29 artifacts.
- `python tests_phase30_acceptance.py` — NOT_RUN. Would rewrite historical Phase 30 artifacts.
- `python tests_phase31_acceptance.py` — NOT_RUN. Would rewrite historical Phase 31 artifacts.
- `python tests_phase32_acceptance.py` — NOT_RUN. Would rewrite historical Phase 32 artifacts.
- `python tests_phase33_acceptance.py` — NOT_RUN. Would rewrite historical Phase 33 artifacts.
- `python tests_phase34_acceptance.py` — NOT_RUN. Would rewrite historical Phase 34 artifacts.
- `python tests_phase35_acceptance.py` — NOT_RUN. Would rewrite historical Phase 35 artifacts.
- `python tests_frontmatter.py` — NOT_RUN. pytest is not installed.
- `python tests_post_extraction.py` — NOT_RUN. Writes the oncology post-extraction pilot directory.
- `production OIDC review` — BLOCKED. OIDC remains unconfigured.
- `qualified clinical review` — NOT_RUN. No qualified clinical reviewer was available in this synthetic engineering run.
