# Phase 11B benchmark plan

The smoke model is the smallest installed generative model, `granite3.2-vision:latest` (2.5B). `gemma3:12b` is installed locally and is not used for this benchmark. No model is downloaded.

The endpoint is `http://127.0.0.1:11434/api/chat`. A non-clinical smoke request has a 45-second timeout. If it fails, the three tasks are not run and the timeout is not increased.

The tasks use synthetic evidence ids `EV-SYN-OBJECTIVE`, `EV-SYN-METHOD`, and `EV-SYN-UNRELATED`. Oncology table text, `MED1-202201`, and `EV-000*` ids are rejected before a request is sent.

Model output is scored against fixed expected answers. It cannot change eligibility, identity, table grids, or production population. `CSR_POST_EXTRACTION_USE_LLM` stays off.
