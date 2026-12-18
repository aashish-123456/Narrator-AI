# Recovery options

No option below was implemented. `extract_pdf`, `pip_bridge.py`, and the CSR template were not changed.

The measured constraint: on this host the first page-3 band used 216.84 s to load `gemma4:31b` on CPU and 238.962 s to decode the image. The 600-second client timeout cancelled the request at 735/739 prompt tokens, before transcript generation. A second, smaller band then stayed open for 5 h 8 m and still did not return a transcript. Safe completion of this scanned page with the current timeout and this CPU runner is not available.

## 1. Keep the current vision path after a resource change

- Code change: none, if the only change is hardware or making sure the model is already loaded before `extract_pdf`.
- Protected behavior: unchanged.
- Locality: stays on `http://127.0.0.1:11434`.
- Coverage: page 3 still depends on the vision transcript. Native pages already have intermediate text. Hybrid pages are unchanged.
- Tables, figures, captions: the orphaned run had not finished those agents. A full rerun would call vision again for pending table and figure regions. Those calls are separate from page 3 and were still pending.
- Validation: one bounded page-3 run, with the model already resident, would be required before a 60-page rerun. This phase did not run it.
- Risk: preloading removes the 216.84 s load from the budget and still leaves a 239 s image decode plus generation inside 600 s. That may still time out. A full-protocol rerun can also stack later image calls, which this host already failed to bound on two requests.
- Test without the full protocol: yes, one page-3 image, one call, no retry. Not executed here.

## 2. Use an already-approved local OCR engine

- `pytesseract` imports. `pytesseract.get_tesseract_version()` raises `TesseractNotFoundError`. The binary is not on `PATH`.
- `OCRConsensus._engines()` skips Tesseract when the binary is missing, then still calls the vision model whenever the gateway is available.
- Installing the binary would not, by itself, skip the vision call. Skipping it would change protected extraction behavior.
- Locality would remain local if a future authorized path used a local binary.
- A Tesseract transcript would still need a page-3 comparison against the image before it could be treated as extracted text.
- Risk of installing it and leaving the vision call in place: the same timeout remains on the critical path.

## 3. Separately authorized scanned-page fallback

A future change, not written in this phase, would have to do all of the following before a document could be marked complete:

- Record the timeout on the region instead of the generic empty-result note.
- Stop the document when one CPU vision call exceeds the timeout, so later table and figure calls do not start.
- Persist per-page status, content hashes, and source page numbers.
- Treat a failed scanned page as incomplete. `CoverageValidator` must run and must not turn a missing page into coverage credit.
- Make the worker stop when its parent process is stopped. PID 51348 survived the shell exit and continued for hours.
- Bound every `/api/chat` call. Two requests in this log stayed open for 5 h 8 m and 2 h 10 m.

That design changes timeout handling and output interpretation. It needs its own authorization.

## 4. Leave scanned-page extraction blocked

This is the disposition for Phase 36.8.

- Page 3 has no transcript.
- The document stays `processing` with coverage 0.
- Study Library does not list it.
- `can_generate()` stays false for the mixed package and for the protocol alone, because the SAP and TLF are foreign and the protocol extract is incomplete.
- No CSR is generated.
- A same-study TLF and a same-study SAP remain required before an ELCA-1016 evidence-backed CSR. Their absence stays a visible dependency. Results are not filled in.

A later full `extract_pdf` of the 60-page file would delete this partial row and start again. That rerun is not authorized by this diagnosis.
