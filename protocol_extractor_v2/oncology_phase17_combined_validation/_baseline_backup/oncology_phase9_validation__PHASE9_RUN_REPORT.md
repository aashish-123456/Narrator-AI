# Phase 9 evidence eligibility run

Headings processed: 33.
Status counts: BLOCKED_MISSING_EVIDENCE 7, BLOCKED_WRONG_STUDY 0, CONTRACT_REVIEW_REQUIRED 0, ELIGIBLE_FOR_PILOT_POPULATION 15, REVIEW_REQUIRED 11.
Contracts requiring human review of the contract itself: 0.
Study identity: CONFIRMED_MATCH 0, UNASSESSED 19, CONFIRMED_MISMATCH 0, ABSTAIN 0.
Table preservation: PASSED 0, FAILED 19, UNVERIFIED 0.
Sections blocked for missing evidence: 7.
Tests: 16 passed, 0 failed, 16 total.
Production integrity: UNCHANGED.
No LLM, Jev SDK, or network call was made. Production population was not permitted.

The prior pilot ledger remains the baseline. Phase 9 reclassifies headings from the stored contracts.
Prior pilot counts were ready 20, review 7, blocked 6.
Limitation: stored TLF grids live under structured_content.table, and the current candidate block keeps only a grid field. Those checks fail closed when the original table object is dropped.
Limitation: every stored identity_status in this package is UNASSESSED. A matching package study id was not treated as verification.
