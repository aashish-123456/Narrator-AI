# Phase 36.5 document review and version-bound acceptance

Phase status: **PARTIAL**.

This run is not clinical validation or production readiness.

| Layer | Status |
|---|---|
| Software tests | 371 passed, 0 failed |
| Document-review route | NOT_COMPLETED |
| Evidence traceability | PASS for the synthetic protocol text layer and the regenerated CSR |
| Review persistence and version binding | PASS for fail-closed and fixture ledger tests |
| OIDC | BLOCKED |
| Rendered document | INSPECTED |
| Clinical review | NOT_VERIFIED |
| Production security | BLOCKED |

The review page now builds a section package from the loaded document through `csr_document_review.render_loaded_review`. Source text and drafted text stay separate. A decision submitted from that page uses the existing ledger with an authenticated principal and fails closed while OIDC is unconfigured. Fixture decisions used in tests are labeled `fixture:` and do not set `accepted_for_population`.

The browser opened `http://127.0.0.1:8766/?nav=library` against a copy of an already extracted protocol library. The Streamlit shell loaded and its health check returned ok. The study list and review widgets did not render, so study selection, section navigation, and a button press were not completed in the browser.

`extract_pdf` on the new 7-page review protocol exceeded 600 seconds and was not retried. The review package and CSR were built from that file's text layer. `pip_bridge.py` remained `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec`.

The regenerated PDF is 23 pages. Page 19, under heading 11.2, contains both mean ages and states that neither value is selected. The draft is labeled "Draft, not approved." Adverse-event 40.0% and serious-adverse-event 10.0% are present. `99.0%` and `SYN-OTHER-9999` are absent. A second insert added no duplicate drafts. Heading 9.6 produced no narrative. `POPULATED` remains 0.

Oncology planned sample size remains unresolved at 30 and 36. The neurology sponsor remains empty. Those checks are in `SAFEGUARD_OBSERVATIONS.json` and were not newly rendered as separate CSRs.

Drafts that cite a page number still fail numeric validation when that number is not part of the source statement, so those sections are not eligible for approval.
