# Phase 8B CPU-batched assembly

Run `phase8b-20261016T150618Z` started 2026-10-16T15:06:18Z.

Decision: `PILOT_INCONCLUSIVE`.

GPT-OSS 20B was stopped before this run. Its `llama-server` process, pid 34612, was using the local GPT-OSS weight blob. After it stopped, free RAM rose from about 0.2 GB to 9.8 GB. The Ollama server itself was left running. Qwen was not enabled.

The recorded non-clinical smoke test to `mistral-small3.2` at `http://127.0.0.1:11434` was reused. No second inference request was sent. The budget was 600 seconds, 16 output tokens, and a 512-token context. It ended after 241.61 seconds with `no error`. The request budget for this run is 600 seconds. A failed request is not retried.

No clinical assembly unit was sent. The queued units remain blocked:

- `U-91119889a4fac850` heading 12 task `classify`: BLOCKED.
- `U-b8faa3f5e314a2b6` heading 12 task `select`: BLOCKED.
- `U-d6e35f5aae414ea4` heading title task `select`: BLOCKED.
- `U-91c0610f32ace844` heading 12 task `select`: BLOCKED.
- `U-3994fb0dc92a2930` heading 14 task `select`: BLOCKED.
- `U-3cfd51586af2c7d7` heading 12 task `draft`: BLOCKED.
- `U-d37a1741d131f18b` heading 12 task `validate_claims`: BLOCKED.
- `U-471d185ac90c8a7d` heading 12 task `assemble`: BLOCKED.
- `U-79f9b93b5453bc3e` heading all task `merge`: BLOCKED.

Checkpoint recovery, timeout preservation, hash mismatch, and the clinical guards were demonstrated with a fake inference function in the test suite. Those tests do not show that Mistral can assemble a CSR on this CPU.

Earlier single requests also failed: 91.52 seconds for a 40-token non-clinical call and 180.15 seconds for one short assembly call. This shorter batched-style smoke test did not produce a completed unit, so completed units per hour and a full CSR estimate are `NOT_CALCULABLE`. Batching has not been shown to help.

The production registry, population map, DOCX, and PDF were not changed. CSR status remains `REVIEW_REQUIRED`. Earlier phase hashes were unchanged.

A separate experiment should use a smaller local model that completes this smoke test. This run did not switch models.

Harness tests:

```
PASS test_stable_id_is_independent_of_list_position
PASS test_resume_skips_completed_units_and_keeps_their_output
PASS test_timeout_preserves_completed_work_and_does_not_retry
PASS test_partial_response_and_unknown_id_are_not_completed
PASS test_clinical_guards_block_population
PASS test_changed_checkpoint_hash_blocks_resume
PASS test_smoke_failure_blocks_clinical_work_and_writers_stay_idle
PASS test_merge_without_validated_drafts_is_not_population_eligible
PASS test_section_assembly_uses_only_completed_drafts_in_order
9 passed, 0 failed, 9 total
```
