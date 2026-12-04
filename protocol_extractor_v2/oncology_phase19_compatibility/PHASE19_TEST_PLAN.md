# Phase 19 test plan

Text PDFs are assessed through the study-package gate.
Scanned and mixed pages are classified by the text layer. OCR is not run.
DOCX and XLSX are expected to be refused by `ensure_pdf`.
Encrypted files are expected to report a missing or wrong password.
Cardiology, COPD, diabetes, and device packages are synthetic and must match only their own SAP.
Heading checks require the intended Protocol, SAP, and TLF ids and reject a distractor and a foreign study.
A missing deaths table must not become a zero-event statement.
Prior suites write under `regression_outputs` when they honor `CSR_PHASE_OUTPUT_ROOT`.
Phase 18's writer is not re-run because it rewrites Phase 18 reports. Its saved fixtures are re-read.
`fill_template` and a browser review are planned as not tested in this environment.
