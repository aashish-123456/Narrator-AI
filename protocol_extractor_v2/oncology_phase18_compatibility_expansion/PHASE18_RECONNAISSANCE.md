# Phase 18 reconnaissance

Phase 17 status was PASSED_WITH_RESTORED_BASELINE_AND_BLOCKED_EXTERNAL_CONFIGURATION.
Its compatibility matrix left scanned PDFs, mixed pages, DOCX, XLSX, encrypted PDFs, listings, figures, amendments, and additional therapeutic areas untested.

Ingestion acceptance is `pip_bridge.ensure_pdf` for PDF and image bytes. The upload control lists pdf, png, jpg, jpeg, tif, tiff, bmp, and webp.
Study isolation is `study_package_gate.assess_package`. Page classification is `study_package_gate.page_surface`.
Table normalization is `csr_post_extraction.normalize_evidence`. Figure captions are `csr_figures.collect_figures` without an explanation call.
Protected hashes were recorded from the Phase 17 path list plus the Phase 17 report files.
Protected files hashed before execution: 67.
Prior suites write under `oncology_phase18_compatibility_expansion/regression_outputs` when `CSR_PHASE_OUTPUT_ROOT` is set.
The oncology source PDF was not sent through extraction. No model was called.
