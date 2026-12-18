# Extraction recovery design

The supervisor is `csr_extraction_supervisor.py`. The child entry is `csr_extraction_job_runner.py`. Neither file changes `extract_pdf` or `pip_bridge.py`.

## What was measured on this host

- RAM: 15.68 GB total, 7.99 GB free at the check.
- CPU: 13th Gen Intel Core i5-1335U, load 6% at the check.
- GPU: `nvidia-smi` is not installed. No usable VRAM was observed.
- Ollama 0.40.6. `GET /api/ps` returned no resident model at the check.
- The configured vision timeout remains 600 seconds inside `extract_pdf`. This phase did not change it.
- Phase 36.8 still stands for page 3: model load about 216.84 seconds, image decode about 238.962 seconds, client cancel at 600 seconds before transcript tokens. A second band stayed open for 5 hours 8 minutes. That path was not rerun.

## Strategy decision

1. The approved model on this CPU already failed the scanned page inside 600 seconds. A new 60-page run was not started.
2. No GPU was available to measure.
3. The Tesseract binary is not on PATH, and the current OCR agent would still call the vision model if it were. No fallback was added inside `extract_pdf`.
4. The ELCA-1016 job stays blocked. A contained record uses `PARTIALLY_EXTRACTED` and coverage 0.

A one-page synthetic PDF with a text layer did finish through the supervisor in about 18 seconds, `llm_calls` 0, pipeline coverage 100. The stored text region is shorter than the source sentence, so that run is not a complete correctness pass.

## Worker rules

- Each job has an id and the source SHA-256.
- States: `QUEUED`, `RUNNING`, `PARTIALLY_EXTRACTED`, `EXTRACTION_FAILED`, `CANCELLED`, `COMPLETED`, `VALIDATION_FAILED`.
- A result that says completed without `validation_passed` is stored as `VALIDATION_FAILED`.
- Cancel sends a graceful tree stop, then a forced tree stop. The test confirmed the child and grandchild were gone.
- A deadline, a dead pid with no result, and a user cancel are stored as different `failure_class` values.
- A client deadline does not claim the Ollama process has exited.
- The same source hash does not start a second worker while one is active or already completed.
- The ELCA sqlite row was read only and is still `processing` with coverage 0.
