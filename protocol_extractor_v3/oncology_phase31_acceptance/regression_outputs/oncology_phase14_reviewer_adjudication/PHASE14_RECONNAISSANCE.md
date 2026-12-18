# Phase 14 reconnaissance

Phase 13 left 19 candidates `UNASSESSED`, with five ambiguous records on pages 12 and 13 and `EV-000924` mapped only to the visible label Supplementary table 6a. The Review screen in `pdf_extractor_ui.py` is the existing Streamlit queue. `study_package_gate.make_confirmation` records `accepted_by_user` as a boolean for a document hash. It does not identify an authenticated reviewer and it does not change an evidence row. No login or reviewer-credential mechanism is present.

The queue is prepared on that Review screen. `authenticated_reviewer()` returns None. A mapping decision, even `ACCEPT_MAPPING`, does not change `identity_status`. A request to confirm identity is refused because the table-level promotion rule is missing and the cited pages do not contain sufficient table-level identity evidence. Package study id, filename, supplement DOI, page order, proximity, a supplementary table label, and the page 16 text "CADLY2 investigators" are not sufficient.

The CSR status remains `REVIEW_REQUIRED`.
