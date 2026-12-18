# Reviewer authorization

Permitted role: `evidence_identity_reviewer`.

This role may record a mapping decision for one evidence row. It may not promote `UNASSESSED` to a confirmed study identity. That action has no supporting policy.

Enforcement point: `csr_phase15_reviewer_authorization.persist_mapping`.

A principal requires `is_logged_in`, a non-empty `sub`, the permitted role, and an integer `exp` later than the decision clock. A string, a display name, or a `reviewer_name` field is rejected. An expired `exp` is rejected and no timestamp is written.

The production Review screen calls this function with `session_source="production"`. That path stays read-only while `auth_configuration_status().operational` is false. Tests pass `session_source="claim-set"` so the same checks can run without creating credentials or an identity provider.

Authorized mapping records, when a real session exists, are written to an isolated ledger. They include the evidence ID, mapping outcome, rationale, OIDC subject, actual timestamp, source PDF hash, and audit ID. They are not written to `csr_evidence.sqlite`.

The isolated preview route is `?nav=review&preview=identity-queue`. It reads the Phase 14 queue and the existing page images. It does not load the registered PDF through extraction.
