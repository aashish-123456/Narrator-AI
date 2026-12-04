# Phase 36.9 report

**PARTIAL.** Software implementation is **75%** (12 of 16 requirements verified). The score is not 80%. The real ELCA-1016 CSR was not generated.

| Measure | Status |
|---|---|
| Software implementation | 75% (12/16 verified; partial and blocked rows are not counted) |
| Extraction reliability | Native one-page job completed with `llm_calls` 0. Scanned ELCA page 3 remains blocked. |
| End-to-end CSR workflow | Synthetic package rendered a 28-page PDF. Study text was not inserted. Real CSR BLOCKED. |
| Evidence traceability | Foreign study id is excluded by `map_evidence`. The rendered PDF has no study claims to trace. |
| Critical-path tests | 18 focused tests passed, 0 failed. Historical suites not run. |
| Clinical review | NOT_VERIFIED |
| Authentication | BLOCKED_NOT_CONFIGURED |
| Production security | Code checks HTTPS, issuer, audience, and secret strength. This host is not production-ready. |

## What was added

- `csr_extraction_supervisor.py` tracks job id, source hash, deadlines, cancellation, and crash recovery outside `extract_pdf`.
- `csr_extraction_job_runner.py` is the child process. It points `DATABASE_URL` at an isolated library before import.
- `csr_package_readiness.py` reports protocol, SAP, and TLF match flags. The advisory default is unchanged.
- The Study Library and package panel can show job state and those flags.

`pip_bridge.py` SHA-256 remains `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec`. The CSR template hash was the same after the Word render.

## Two tracks

The synthetic package `SYN-P369-8801` is labelled a synthetic fixture. Its protocol, SAP, and TLF match. With hard enforcement on, Word wrote `synthetic_csr/SYN-P369-8801_synthetic_csr.docx` and a 28-page PDF. The PDF text does not contain `SYN-P369-8801`, the synthetic table value, or a foreign study id. `POPULATED` was not set.

ELCA-1016 stays `processing`, coverage 0, with 1,196 intermediate text regions. Page 3 was not rerun. This host has 15.68 GB RAM, no `nvidia-smi`, and Ollama 0.40.6 with no model resident at the check. A same-study TLF and SAP are still absent.

A one-page synthetic text PDF finished in the supervisor in about 18 seconds with no model call. The stored text drops the end of the source sentence, so pipeline coverage of 100 is not a full transcript.

## Next actions

1. Keep the 60-page ELCA extract stopped on this CPU.
2. Use a machine with a GPU, or authorize a local OCR path that does not hide a failed scanned page, before another page-3 vision call.
3. Pass validated section text and matched tables into the renderer. A template shell is not a study CSR.
4. Supply a same-study SAP and TLF before any ELCA-1016 draft.
5. Configure real OIDC values in `secrets.toml` before treating review as authenticated.

## Blockers configured after this report

The synthetic draft `synthetic_csr/SYN-P369-8801_supported_draft.pdf` now quotes the matched protocol and the matched table line. The PDF contains `SYN-P369-8801`, `Draft, not approved.`, and `1/10`. It does not contain `ELCA-1016` or `A-101-WART-303`. The template hash was unchanged. `POPULATED` was not set.

A wrapped one-page extract completed and stored `It is only a worker-path check.` The earlier short line was the fixture text running off the page. The worker now uses the repository virtualenv that contains `openai`. A pipeline failure is recorded as `EXTRACTION_FAILED` / `worker_crash`.

Tesseract 5.4.0 is installed at `C:\Program Files\Tesseract-OCR\tesseract.exe`. Page 3 OCR wrote 1,485 characters to `page3_ocr/page3.txt` with no model call. The ELCA library row is still `processing` with coverage 0. That transcript is not a completed extraction.

OIDC stays `BLOCKED_NOT_CONFIGURED`. No `secrets.toml` and no client id or client secret are present, so none were invented. The display adapter is Intel Iris Xe, which cannot hold `gemma4:31b`. The 60-page vision extract was not rerun. A same-study ELCA SAP and TLF are still absent. Clinical review remains `NOT_VERIFIED`.
