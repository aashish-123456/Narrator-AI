# Page 3 vision timeout

Status: **ESTABLISHED** for the 600-second failure. Extraction remains **NOT_COMPLETED**. No new model call was made in this phase.

## Where the 600 seconds went

The Phase 36.6 client log contains one line, `LLM call failed (ollama): timed out`. The Ollama server log identifies that call.

`coronary artery disease.pdf` page 3 has no text layer (0 characters, 1 embedded image, 0 drawings). `PageProfiler` stored it as `scanned`. `OCRConsensus` is the only agent that calls the vision model for that page. `image_batch.prepare` splits a 1275×1650 page, after the 1100-pixel width cap, into two bands. The server log shows those two image sizes inside the `OCRConsensus` window: 621 image tokens, then 92 image tokens.

Observed timeline for the first band (`server.log`, local time):

| Time | Evidence |
|---|---|
| 14:58:43 | Extractor process starts |
| 14:59:28 | Ollama accepts the model load. `mmap` disabled, `reason=cpu`. RAM 15.7 GiB total, 7.8 GiB free, 37.6 GiB swap free. Model size 16,981,447,145 bytes. `size_vram` 0. |
| 15:03:06 | `llama-server started in 216.84 seconds` |
| 15:03:06 onward | Slot task 0 starts. Prompt length 739 tokens. First 52 tokens take 40.30 s (1.29 tokens/s). |
| during task 0 | `decoding image batch 1/1, n_tokens_batch = 621`, then `image decoded (batch 1/1) in 238962 ms` |
| 15:09:28 | `POST /api/chat` returns HTTP 500 after `10m0s`. Next line: `srv stop: cancel task, id_task = 0` |
| at cancel | Slot release `n_tokens = 735` of a 739-token prompt. No `eval time` / `n_gen` line for task 0. |

The 600-second value is one client timeout on one `POST /api/chat`. `OllamaProvider._native_complete` posts with `stream: false` and `timeout=settings.ollama_timeout_seconds` (600). The access-log duration is exactly `10m0s`. It is not a sum of earlier pipeline stages. Those stages had already committed:

- `DocumentClassifier` 196 ms
- `PageProfiler` 585 ms
- `LayoutDetector` 6,731 ms
- `TextExtractor` 25,959 ms

Model load completed. Image preprocessing on the server completed for that band (238.962 s) and was logged as the request was cancelled. Prompt evaluation had reached 735/739 tokens. Transcript generation had not started. The timeout is the HTTP client closing the request. Ollama then cancelled the llama slot. The failure layer is the client timeout while the CPU runner was still inside prompt/image processing.

The client exception text is `timed out`. That is the httpx timeout string. Combined with the server line at exactly 10 minutes, the boundary is the configured 600-second read of that one response. There is no separate Ollama error saying the model failed to load.

## Second band, after the timeout

`OCRConsensus` did not commit until `2026-10-20 14:47:43` UTC (`started_at` is written when the agent row is inserted, at the end of the agent). Its `duration_ms` is 19,095,678, which starts at about 14:59:27 local, the same minute as the model load.

The next server request starts as the first one is cancelled and ends at 20:17:42 local, HTTP 500, duration `5h8m12s`, task 4, image batch of 92 tokens. Prompt processing for that smaller image reached 206/210 tokens in 212.84 s and the sampler was initialized. The slot was released at 221 tokens, so about 11 tokens exist past the prompt. No generation-rate lines were written during the remaining hours.

That request stayed open far longer than 600 seconds. The log shows the same cancel pattern as the first call (`HTTP 500`, then `srv stop: cancel task`), so the connected client eventually went away, but the configured 600-second timeout did not end this call. The reason the second call escaped the timeout is not established. It is a separate defect from the first band's measured CPU overrun.

## Process cleanup

Stopping the Phase 36.6 shell (PID 14080) at 15:12 local did not stop its Python child. PID 51348, command `_run_mixed_pipeline.py`, was still alive when this phase inspected the machine. It kept issuing `/api/chat` calls after `OCRConsensus` committed at 20:17. Those later calls are later pipeline agents (tables and figures were still `pending` when the child was stopped). They are not additional evidence about page 3.

This phase stopped PID 51348. Ollama cancelled the in-flight task 62 at 23:04 local (`5m57s`, HTTP 500). The log then says `all slots are idle`. The document row was not given a terminal status.

## What is not claimed

CPU utilization percent during the historical call was not sampled. The memory and `size_vram: 0` figures are the server's own lines. No new inference was run to reproduce the timeout.
