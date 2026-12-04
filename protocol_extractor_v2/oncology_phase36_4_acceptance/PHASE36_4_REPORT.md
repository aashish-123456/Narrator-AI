# Phase 36.4 evidence coverage and controlled review

Phase status: **PARTIAL**.

Software tests can pass while clinical review and production OIDC stay blocked. This run is not clinical validation or production readiness.

| Layer | Status |
|---|---|
| Code tests | 367 passed, 0 failed |
| End-to-end workflow | PARTIAL |
| OIDC | BLOCKED |
| Clinical review | NOT_VERIFIED |
| Production security | BLOCKED |

Coverage rows: 225. POPULATED: 0.

Stage counts:

```
{
  "EVIDENCE_NOT_FOUND": 209,
  "DRAFT_NOT_VALIDATED": 5,
  "INSUFFICIENT_OR_CONTRADICTORY": 5,
  "EXTRACTION_FAILED": 1,
  "AWAITING_REVIEWER": 4,
  "EXPLICITLY_NOT_APPLICABLE": 1
}
```

Authenticated acceptance stays fail-closed. A fixture decision is recorded by the existing ledger only in tests and does not set `accepted_for_population`.

The review page calls `csr_evidence_coverage.render_workspace` when a coverage package is in session. The full review route was not opened because it requires a loaded document. The workspace component was opened in a browser at `http://127.0.0.1:8765` through `review_workspace_preview.py`. The page showed `BLOCKED_NOT_CONFIGURED`, stage counts with an explicit statement that they are not a completion percentage, and separate rows for a conflict, a planned-sample-size conflict, and an extraction failure.

Extraction model gemma4:31b: NOT_RUN / PASS.
`pip_bridge.py` SHA-256 `249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec`.

Checks:

- `coverage_total`: True
- `populated_zero`: True
- `foreign_excluded`: True
- `oidc_blocked`: True
- `extraction`: True
- `protected`: True
- `reprocess_isolated`: True
- `card_age_conflict`: True
- `onc_planned_n_unresolved`: True
- `neuro_sponsor_empty`: True
