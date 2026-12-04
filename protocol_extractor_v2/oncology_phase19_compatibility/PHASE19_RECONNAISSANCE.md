# Phase 19 reconnaissance

Upload acceptance is `pdf_extractor_ui` file types pdf, png, jpg, jpeg, tif, tiff, bmp, and webp, then `pip_bridge.extract_pdf`.
`extract_pdf` was not called. It is the Gemma extraction path.
Study identity is `study_package_gate.assess_package`. Page classification is `page_surface`.
Evidence normalization is `csr_post_extraction.normalize_evidence`. Heading contracts come from `csr_phase9_gate.reviewed_contract`.
Retrieval is `csr_post_extraction.retrieve`. Drafting in this run is the deterministic draft, with model use off.
Figure captions use `csr_figures.collect_figures`. Abbreviations use `abbreviation_engine` with `use_llm=False`.
The production DOCX/PDF exporter is `csr_export.fill_template`, which uses Word COM. It was not called.
Reviewer submission stays read-only. OIDC operational: False.
Dependency versions: {"streamlit": "1.56.0", "Authlib": "1.9.1", "PyMuPDF": "1.25.1", "openpyxl": "3.1.5", "python-docx": "1.2.0"}.
DOCX, XLSX, OCR, and a production password field are not on the upload path. No side parser was added to stand in for them.
The UI help text says encrypted PDFs are supported. `assess_package` refuses an encrypted file before identity extraction.
