# Phase 8 Mistral Small 3.2 assembly pilot

Run `phase8-20261016T110653Z` started 2026-10-16T11:06:53Z.

Decision: `PILOT_BLOCKED`.

Mistral Small 3.2 is installed locally as `mistral-small3.2:latest` (24.0B, Q4_K_M, digest `5a408ab55df5`). Ollama 0.35.1 served it at `http://127.0.0.1:11434`. The loaded runtime reported `size_vram` 0 and a 4096-token context. `nvidia-smi` is unavailable. The machine has 15.7 GB RAM.

A non-clinical JSON smoke test, limited to 40 generated tokens and a 1024-token context, timed out after 91.52 seconds and returned no token count. The clinical evaluation was not started. No Protocol, SAP, TLF, or evidence text was sent. GPT-OSS and Qwen were not used for this pilot.

The five representative cases were frozen but not executed:

- `P8-A` STRAIGHTFORWARD_NARRATIVE: REFERENCE_PENDING.
- `P8-B` CROSS_DOCUMENT: REFERENCE_PENDING.
- `P8-C` MISSING_SAFETY: REFERENCE_CONFIRMED_ABSTAIN.
- `P8-D` SPONSOR_OR_TERMINOLOGY: REFERENCE_CONFIRMED_ABSTAIN.
- `P8-E` NUMERICAL_GRID: REFERENCE_CONFIRMED_ABSTAIN.

Cases C, D, and E have Phase 7A reference labels. Cases A and B remain `REFERENCE_PENDING` because no independently reviewed narrative gold label exists. No correctness score was calculated.

Evidence-selection, narrative-fidelity, and template-assembly rates are `NOT_CALCULABLE`. Manual-assembly time savings are `NOT_CALCULABLE`.

No candidate was eligible for population. The production population map, Evidence Registry, DOCX, and PDF were not written. CSR status remains `REVIEW_REQUIRED`.

Baseline hashes were unchanged at the end of this run.

Harness tests:

```
PASS test_remote_or_non_mistral_model_is_rejected
PASS test_unknown_evidence_and_malformed_output_are_not_repaired
PASS test_safety_sponsor_quarantine_and_grid_guards
PASS test_draft_cannot_cite_unselected_evidence
PASS test_pending_metrics_are_not_calculable_and_writers_are_not_called
PASS test_smoke_failure_blocks_clinical_batch_and_baselines_stay_unchanged
PASS test_repeated_metric_calculations_match
7 passed, 0 failed, 7 total
```

A practical rerun needs a local runtime that completes the non-clinical structured smoke test well inside the timeout, with enough memory or GPU headroom for the 15 GB model.
