# CAD extraction timeout root cause

Status: **NOT_COMPLETED**. `extract_pdf` was not rerun in Phase 36.7.

## Artifact inspected

Isolated database from the Phase 36.6 run, read only:

`oncology_phase36_6_acceptance/pipeline_library/pip.sqlite`

Document `fccb3d2f525c4a2caf46279f12045359`, filename `coronary artery disease.pdf`.

| Field | Value |
|---|---|
| Status | `processing` |
| Pages | 60 |
| Coverage | 0.0 |
| TextExtractor regions | 1196 extracted |
| OCRConsensus | 1 region, page 3, status `failed` |
| Still pending | TableIntelligence 12, VisualExtractor 7, DiagramInterpreter 5, CaptionLinker 3, IndexExtractor 27 |

The Study Library query used by the application returns only `complete` and `needs_review`. A child process pointed at this database did not list `coronary artery disease.pdf`. The partial row is not shown as a finished protocol.

## What page 3 is

Source PDF `coronary artery disease.pdf`, SHA-256 `b0f35fe25a1b70d477d4e9c6c79eb99adc3f76d7976d2c5eccbfb3dd590a959e`.

Stored page row:

- kind `scanned`
- chars `0`
- image_area_ratio `0.773`
- vector drawings `0`

Independent text-layer measurement of the same file, using the same classification rule as `PageProfiler`:

- page 3 chars `0`
- image area `1.0`
- drawings `0`
- kind `scanned`

Pages 16, 19, 20, 21, and 35 are hybrid and still have a text layer. They were not the OCR target. This phase does not propose skipping OCR for those pages.

Layout creates one full-page `OCRConsensus` region when the page kind is scanned. That is the region now marked failed on page 3.

## The call that timed out

`OCRConsensus` calls the configured local model when the gateway is available and the page is scanned. `pip_bridge.py` allows that call because the prompt is the OCR Consensus Agent prompt. The protected file was not modified.

`LLMGateway.json` catches provider exceptions, logs `LLM call failed (ollama): <error>`, and returns an empty response. It does not abort the pipeline.

The Phase 36.6 process log contains exactly one such line:

`LLM call failed (ollama): timed out`

`ollama_timeout_seconds` is 600. During that run, `GET /api/ps` showed `gemma4:31b` loaded at about 17 GB with `size_vram: 0`. The model was running without GPU memory. The configuration comment for this timeout states that local vision on CPU is minutes per image.

After the empty response, `OCRConsensus` had no transcript. Tesseract did not supply one. The region was marked failed with the existing empty-result note: `scanned page and no OCR engine or LLM key available`. That note is the generic empty-result text. The timeout log is the specific failure. There is no separate evidence of a missing API key; local routing removes `OLLAMA_API_KEY` on purpose.

The process was then stopped at 803,832 ms (exit 4294967295) so a later table or figure vision call would not start. Those agents were still pending. The document was never committed as complete.

`gemma4:31b` was still resident when Phase 36.7 checked `/api/ps`. No new inference call was started.

## What this is not

- It is not a completed extraction with a slow post-process.
- It is not a cache hit. The row is still `processing`.
- It is not evidence that native-text pages were sent through OCR. Page 3 has no text layer.

## Proposed change, not implemented

Leave `extract_pdf` and `pip_bridge.py` unchanged. A future authorized change could record the timeout text on the failed region and could decide whether a single CPU vision timeout should stop the document instead of continuing into more image calls. That would change timeout handling or output interpretation and was not done here.
