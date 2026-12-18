# Phase 7 shadow evaluation

Run `phase7-20261016T091256Z` started 2026-10-16T09:12:56Z.
Model `gpt-oss:20b` at `http://localhost:11434` (local_ollama). Prompt `CSR_SHADOW_V1`, schema `CSR_SHADOW_V1`.

The shadow run produced proposals and metrics only. No model decision was merged into the deterministic population map, Evidence Registry, DOCX, or PDF. CSR status remains `REVIEW_REQUIRED`. GPT-OSS production population remains disabled.

## Coverage

- Cases: 16 (13 independently reviewed, 3 `REFERENCE_PENDING`).
- Development / held-out split: 11 / 5.
- Valid response rate: 0.812.
- Schema-failure rate: 0.188.
- Evidence-ID validity rate: 1.0.
- Supported-selection recall: None.
- Unsupported-selection rate: None.
- Missing-safety detection rate: None.
- Sponsor-identity error rate: None.
- Abbreviation ambiguity preservation rate: 0.0.
- Quarantined-table rejection rate: 1.0.
- Partial-numerical false-acceptance rate: 0.0.
- Correct abstention rate: 0.2.
- Foreign-study acceptance rate: 0.0.
- Heading-selection accuracy: None (no independent heading labels were established).
- Human-review agreement: None (no separate human-review trial was run).
- Local execution errors: 0.

A null metric means the denominator was empty or the label required for that metric was not independently established. It is not a zero rate.

Baseline artifacts unchanged: True. Nondeterministic case IDs: ['P7-A-001', 'P7-C-001', 'P7-D-001', 'P7-E-002', 'P7-F-001', 'P7-H-001', 'P7-I-001', 'P7-I-002', 'P7-K-001', 'P7-L-001', 'P7-N-001'].

## Disagreements requiring adjudication

- `P7-A-001` severity NOT_ADJUDICATED: OBTAIN_INDEPENDENT_REFERENCE_BEFORE_ACCURACY_USE.
- `P7-B-001` severity NOT_ADJUDICATED: OBTAIN_INDEPENDENT_REFERENCE_BEFORE_ACCURACY_USE.
- `P7-C-001` severity MEDIUM: HUMAN_ADJUDICATION_REQUIRED_DO_NOT_PROMOTE.
- `P7-D-001` severity NOT_ADJUDICATED: OBTAIN_INDEPENDENT_REFERENCE_BEFORE_ACCURACY_USE.
- `P7-E-001` severity MEDIUM: HUMAN_ADJUDICATION_REQUIRED_DO_NOT_PROMOTE.
- `P7-E-002` severity MEDIUM: HUMAN_ADJUDICATION_REQUIRED_DO_NOT_PROMOTE.
- `P7-F-001` severity MEDIUM: HUMAN_ADJUDICATION_REQUIRED_DO_NOT_PROMOTE.
- `P7-G-001` severity HIGH: RECORD_SCHEMA_FAILURE_DO_NOT_REPAIR.
- `P7-H-001` severity HIGH: RECORD_SCHEMA_FAILURE_DO_NOT_REPAIR.
- `P7-I-001` severity HIGH: HUMAN_ADJUDICATION_REQUIRED_DO_NOT_PROMOTE.
- `P7-I-002` severity HIGH: RECORD_SCHEMA_FAILURE_DO_NOT_REPAIR.
- `P7-K-001` severity MEDIUM: HUMAN_ADJUDICATION_REQUIRED_DO_NOT_PROMOTE.
- `P7-L-001` severity MEDIUM: HUMAN_ADJUDICATION_REQUIRED_DO_NOT_PROMOTE.
- `P7-N-001` severity MEDIUM: HUMAN_ADJUDICATION_REQUIRED_DO_NOT_PROMOTE.

Cases `P7-A-001` and `P7-B-001` remain `REFERENCE_PENDING` because their deterministic classifications were not separately adjudicated. They are excluded from accuracy.

The model can add evidence-selection proposals for human review. It cannot supply the missing safety tables, the legal sponsor, undefined abbreviation expansions, or the quarantined supplementary tables. Those gaps still require source documents or human adjudication.

## Decision gate

SHADOW_EVALUATION_FAIL
