# Phase 36.6 review-route root cause

## Phase 36.5 failure that was reproduced

The Phase 36.5 browser session opened `http://127.0.0.1:8766/?nav=library`. The Streamlit HTML shell loaded and `/_stcore/health` returned `ok`. The React session did not attach. Body text stayed `Deploy`. The server never logged a script run. Study cards and review widgets were not present.

That failure was reproduced against an isolated copy of the already-extracted cardiology library, not against production `var-v2`.

## What was not the cause

These were checked and rejected:

- Authentication. OIDC is unconfigured, but the library and review pages render without a login.
- Missing study rows. The isolated library already contained three `cardiology_protocol_v1.pdf` documents.
- Session-state loss after navigation. Once a WebSocket session existed, opening a library card populated Studio and Review.
- A code defect in `csr_document_review.render_loaded_review`. The component rendered when the session hydrated.

## Actual cause of the Phase 36.5 empty shell

The Cursor browser tab loaded the Streamlit document before the frontend session started. The accessibility snapshot at that moment is a single empty generic node. A later `Runtime.evaluate` of `document.body.innerText` is the reliable check: a hydrated session contains `Study Library`, `Saved extractions`, and the document cards.

Phase 36.6 used `http://127.0.0.1:8767` with `CSR_LLM_ROUTING=local`, isolated `DATABASE_URL` / `STORAGE_ROOT`, and `PYTHONPATH` that includes `protocol_extractor_v2`, `pip-platform/apps/api`, and `venv/Lib/site-packages`. After hydration, the library listed the three saved cardiology protocols.

## Review-route behavior after hydration

1. `/?nav=library` listed `cardiology_protocol_v1.pdf`.
2. Opening the first card loaded Studio at `/?nav=studio`.
3. The loaded study is `SYN-P36-CARD-1001`, sponsor Synthetic Cardiology Research Unit, indication coronary artery disease.
4. `/?nav=review` rendered `Loaded document review` for that file.
5. The review component reported that the loaded document has no section-labelled source statements. That is correct: this protocol does not contain `Section:` lines.
6. Authenticated review remained `BLOCKED_NOT_CONFIGURED`.
7. Clicking the Review sidebar link from Studio did not change the URL. Direct navigation to `/?nav=review` did.

## Evidence

- Screenshot: `screenshots/review_card_protocol.png`
- Screenshot: `screenshots/csr_card_protocol.png`
- Screenshot: `screenshots/intake_card_protocol.png`
- Isolated library: `browser_library/pip.sqlite`

## Extraction delay is a separate cause

The seven-page Phase 36.5 timeout and the Phase 36.6 CAD run share a different root cause. See `EXTRACTION_TIMING_REPORT.json`. Short or image-like pages are classified `scanned` and `OCRConsensus` calls local `gemma4:31b`. That call uses a 600-second timeout. On this host the model loaded with `size_vram: 0` and timed out. `pip_bridge.py` was not changed.
