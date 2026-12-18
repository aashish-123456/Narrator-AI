# Phase 36.8 report

**PARTIAL.** The page-3 timeout is explained by the server log. The ELCA-1016 extract is still incomplete, and no CSR was generated.

| Layer | Status |
|---|---|
| Timeout diagnosis | ESTABLISHED |
| Controlled diagnostic execution | NOT_RUN (existing logs were sufficient; no new model call) |
| Partial-output integrity | CONTAINED |
| Source package isolation | PASS |
| Extraction recovery | BLOCKED |
| Evidence traceability | NOT_READY |
| CSR generation | NOT_RUN |
| OIDC and authorization | BLOCKED |
| Clinical review | NOT_VERIFIED |
| Production security | BLOCKED |
| Software tests | 32 passed, 0 failed |

## Protected assets

`pip_bridge.py` SHA-256 `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec`, 65,545 bytes. `extract_pdf` was not edited. CSR template SHA-256 `c2434c646ca4441b06bb0735ead8d1a00e85da8d3fc3bf782dc8f0747875dd77`. Phase 36.7 artifacts were not overwritten.

## Timeout

Page 3 of `coronary artery disease.pdf` has no text layer. The first vision band was one `POST /api/chat` to local `gemma4:31b`. Ollama loaded the 17 GB model on CPU in 216.84 s (`size_vram` 0, 7.8 GiB free of 15.7 GiB). Image decode then took 238.962 s. At exactly 10 minutes the client timeout closed the request (HTTP 500, task cancelled) with prompt tokens at 735/739 and no generated transcript.

A second, smaller band stayed open for 5 h 8 m and also produced no usable transcript. The 600-second setting did not end that call. Why it stayed open is not established.

The Phase 36.6 shell exit left Python PID 51348 running. This phase stopped that process. The document is still `processing`.

## Package

| File | Identity | Eligible for the ELCA-1016 CSR |
|---|---|---|
| `coronary artery disease.pdf` | MATCH `ELCA-1016` (page text and running header: Spectranetics Corporation, Version 1.0) | false, extraction incomplete |
| `Tables and figures.pdf` | FOREIGN | false |
| `SAP_002(Common Warts).pdf` | FOREIGN `A-101-WART-303` | false |

`can_generate()` is false. The advisory default and the enforced hard block were both retested and left unchanged. `POPULATED` was not advanced. A same-study TLF and SAP are still required before an evidence-backed CSR. Missing results were not invented.

## Partial output

1,196 native text regions (83,099 characters, 59 pages) are committed and are an intermediate text stage. Page 3 failed OCR. Coverage is 0 because `CoverageValidator` never ran. Study Library hides the row. `extract_pdf` would delete it on a future run rather than resume it. It was not marked complete.

## Recommendation

Stop and retain the blocked status. Do not rerun the 60-page `extract_pdf` on this CPU host with the current 600-second timeout. The next authorized decision is an infrastructure move onto a GPU or enough RAM for the model to be resident before extraction, or a separately authorized change that fails a scanned page closed and stops the worker when its parent stops. Neither change is included here.
