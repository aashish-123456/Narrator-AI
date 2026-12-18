# Phase 7A reference adjudication and harness validation

Run `phase7a-20261016T095224Z` started 2026-10-16T09:52:24Z.
The original Phase 7 run remains `SHADOW_EVALUATION_INCONCLUSIVE`. This phase did not resume the interrupted model call.

No LLM, Ollama process, or external data service was invoked. No production export or CSR mutation occurred. CSR status remains `REVIEW_REQUIRED`.

## Artifact inspection

Phase 7 files present: `PHASE7_REPORT.md`, `evaluation_manifest.json`, `evaluation_cases.jsonl`, `evaluation_metrics.json`, `disagreement_ledger.json`, `reference_labels.jsonl`, and `reproducibility_integrity.json`.

Phase 7 files absent: `shadow_model_outputs.jsonl`, `shadow_model_outputs_pass2.jsonl`, and any test-execution log inside the Phase 7 directory.

The recorded stop reason is CPU-only GPT-OSS execution with `size_vram` 0 on 15.7 GB RAM. The fixed-set run had not completed after 24 minutes.

Input hashes unchanged after validation: True.
Inference attempts recorded by the network guard: none.

## Reference results

- Total cases: 16.
- Confirmed decisions: 6 (P7-B-001, P7-C-001, P7-D-001, P7-E-001, P7-K-001, P7-N-001).
- Confirmed abstentions: 9 (P7-E-002, P7-F-001, P7-G-001, P7-H-001, P7-I-001, P7-I-002, P7-J-001, P7-L-001, P7-M-001).
- Pending: 1 (P7-A-001).
- Unresolvable from the package: 0.
- Qualified human review still required: P7-A-001, P7-J-001, P7-L-001.

All ten requested clinical categories are represented in the 16 cases. The supported-claim category is represented by `P7-A-001`, but its cited protocol page is an image with an empty text layer, so that label remains pending.

`P7-J-001` supports withholding an invented PSPDR expansion. Protocol page 27 does contain the expansion, and that passage was not included in the case, so the case does not establish that the abbreviation is undefined in the package.

## Metrics

- Valid model outputs: 0.
- Invalid model outputs: 0.
- Missing model outputs: 16.
- Independently comparable decisions: 0.
- Excluded from accuracy: 16.
- Precision: NOT_CALCULABLE.
- Recall: NOT_CALCULABLE.
- Accuracy: NOT_CALCULABLE.
- Case-level model disagreements: none, because no model output exists.

Precision, recall, and accuracy are `NOT_CALCULABLE` because the original run produced no model output. That is not a zero score. The 16-case set is a scoped harness set, not proof of production-level clinical reliability. Passing harness tests do not measure model accuracy.

Metrics that can be stated now are the reference-status counts and the missing-output count. Safety, sponsor, abbreviation, quarantine, partial-numerical, identity, and abstention rates require a future shadow run against these labels.

## Harness

Command: `C:\Users\aashish\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe C:\Users\aashish\Downloads\AI-Tool-Stack\protocol_extractor_v2\tests_phase7a_harness.py`.
Interpreter: `C:\Users\aashish\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe`.
Result: 15 passed, 0 failed, exit code 0.

Safeguards:

- unknown_evidence_rejected: passed.
- malformed_output_not_repaired: passed.
- missing_safety_guard: passed.
- sponsor_guard: passed.
- abbreviation_guard: passed.
- quarantine_guard: passed.
- partial_numerical_guard: passed.
- pending_excluded: passed.
- abstention_separate: passed.
- registry_write_blocked: passed.
- document_writer_blocked: passed.
- baseline_unchanged: passed.
- repeatable_metrics: passed.
- hash_mismatch_detected: passed.
- no_inference_request: passed.

## Decision

REFERENCE_SET_PARTIALLY_READY

The confirmed subset can support a scoped shadow evaluation of missing safety evidence, legal-sponsor abstention, SAE and HD-WLE ambiguity, quarantined S3–S5 rejection, partial numerical rejection, study-identity separation, planned-versus-observed safety text, and non-clinical noise. Supported-claim selection accuracy remains unavailable until `P7-A-001` receives a qualified review of protocol page 3.
