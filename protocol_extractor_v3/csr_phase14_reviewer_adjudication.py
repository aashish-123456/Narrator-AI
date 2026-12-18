"""Phase 14 reviewer queue. Mapping decisions stay separate from study identity.

No authenticated reviewer mechanism exists in this project. Document confirmation in
study_package_gate.make_confirmation stores a boolean, not a reviewer identity, and it
does not change an evidence row. This module therefore prepares the queue and refuses
identity changes. It does not call a model or read a PDF.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

PHASE14_VERSION = "CSR_PHASE14_REVIEWER_ADJUDICATION_V1"
UNASSESSED = "UNASSESSED"
PENDING = "PENDING"
ACCEPT_MAPPING = "ACCEPT_MAPPING"
REJECT_MAPPING = "REJECT_MAPPING"
UNRESOLVED = "UNRESOLVED"
DEFERRED = "DEFERRED"
MAPPING_DECISIONS = (ACCEPT_MAPPING, REJECT_MAPPING, UNRESOLVED, DEFERRED)
CONFIRM_IDENTITY = "CONFIRM_IDENTITY"
AMBIGUOUS_EVIDENCE_IDS = frozenset({
    "EV-001041", "EV-001047", "EV-001052", "EV-001060", "EV-001074",
})
MAPPING_OBSERVATION_ID = "EV-000924"
CADLY2_OBSERVATION_ID = "EV-001147"
PROVENANCE_FIELDS = (
    "document_name", "document_hash", "page_number", "page_range",
    "original_heading", "original_order", "source_origin", "identity_status", "study_id",
)
MISSING_PROMOTION_RULE = (
    "No existing rule promotes an evidence row from UNASSESSED to a table-level match. "
    "study_package_gate.ACCEPTED_FOR_PACKAGE confirms a document hash for a package and "
    "does not record an authenticated reviewer or set evidence identity_status."
)
QUEUE_PATH = Path(__file__).resolve().parent / "oncology_phase14_reviewer_adjudication" / "reviewer_queue.json"


def authenticated_reviewer():
    """Return the signed-in reviewer. None when the app has no authentication mechanism."""
    return None


def _table(row: dict):
    structured = row.get("structured_content")
    if not isinstance(structured, dict):
        return None
    table = structured.get("table")
    return table if isinstance(table, dict) else None


def table_content_sha256(table) -> str | None:
    if not isinstance(table, dict) or "headers" not in table or "rows" not in table:
        return None
    payload = json.dumps(
        {"headers": table.get("headers"), "rows": table.get("rows")},
        ensure_ascii=False, sort_keys=True, default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_queue(observations: list[dict], rows_by_id: dict[str, dict]) -> dict:
    """Prepare one review card per Phase 13 observation. Do not decide identity."""
    candidates = []
    for observation in observations:
        evidence_id = observation.get("evidence_id")
        row = rows_by_id.get(evidence_id) or {}
        table = _table(row)
        observed = observation.get("observed_text") or {}
        titles = list(observed.get("table_titles") or [])
        mapped = observed.get("mapped_table_title")
        candidates.append({
            "evidence_id": evidence_id,
            "document_name": row.get("document_name") if "document_name" in row else None,
            "source_pdf_sha256": observation.get("source_pdf_sha256"),
            "source_page": observation.get("source_page"),
            "source_page_image": observation.get("source_page_image"),
            "visible_table_labels": titles,
            "mapped_table_label": mapped,
            "visible_identity_text": list(observation.get("visible_identity_text") or []),
            "source_text": {
                "mapping_evidence": observation.get("mapping_evidence"),
                "ambiguity_or_missing_evidence": observation.get("ambiguity_or_missing_evidence"),
            },
            "provenance": {field: copy.deepcopy(row.get(field)) for field in PROVENANCE_FIELDS if field in row},
            "stored_study_id_is_proof": False,
            "table_headers": copy.deepcopy(table.get("headers")) if isinstance(table, dict) and "headers" in table else None,
            "table_row_count": len(table.get("rows")) if isinstance(table, dict) and isinstance(table.get("rows"), list) else None,
            "table_content_sha256": table_content_sha256(table),
            "phase13_unique_table_mapping": observation.get("unique_table_mapping"),
            "phase13_review_outcome": observation.get("review_outcome"),
            "phase13_identity_evidence_result": observation.get("identity_evidence_result"),
            "ambiguous_candidate": evidence_id in AMBIGUOUS_EVIDENCE_IDS,
            "mapping_observation_only": evidence_id == MAPPING_OBSERVATION_ID,
            "cadly2_text_is_identity_evidence": False,
            "identity_status": UNASSESSED,
            "mapping_decision": None,
            "identity_decision": None,
            "reviewer_rationale": None,
            "decision_status": PENDING,
        })
    return {
        "version": PHASE14_VERSION,
        "authorized_reviewer_available": authenticated_reviewer() is not None,
        "authorization_gap": "AUTHORIZED_REVIEWER_REQUIRED",
        "missing_identity_rule": MISSING_PROMOTION_RULE,
        "candidate_count": len(candidates),
        "candidates": candidates,
    }


def empty_ledger() -> dict:
    return {"decisions": {}, "audit": [], "next_audit": 1}


def _audit_id(ledger: dict) -> str:
    number = int(ledger.get("next_audit") or 1)
    ledger["next_audit"] = number + 1
    return f"AUD-{number:04d}"


def _candidate(queue: dict, evidence_id: str) -> dict | None:
    for item in queue.get("candidates") or []:
        if item.get("evidence_id") == evidence_id:
            return item
    return None


def _same_submission(existing: dict, submission: dict, reviewer_identity, timestamp) -> bool:
    return (
        existing.get("mapping_decision") == submission.get("mapping_decision")
        and existing.get("identity_decision") == submission.get("identity_decision")
        and existing.get("rationale") == submission.get("rationale")
        and existing.get("reviewer_identity") == reviewer_identity
        and existing.get("timestamp") == timestamp
        and existing.get("applied") is True
    )


def apply_decision(queue: dict, ledger: dict, submission: dict, *, reviewer=None, timestamp=None) -> dict:
    """Record a workflow decision. Identity status stays UNASSESSED.

    `reviewer` is accepted only when the caller already obtained it from an
    authenticated mechanism. This function does not create a reviewer or a timestamp.
    """
    evidence_id = submission.get("evidence_id") if isinstance(submission, dict) else None
    candidate = _candidate(queue, evidence_id)
    mapping = submission.get("mapping_decision") if isinstance(submission, dict) else None
    identity_decision = submission.get("identity_decision") if isinstance(submission, dict) else None
    rationale = submission.get("rationale") if isinstance(submission, dict) else None
    before = UNASSESSED
    reviewer_identity = reviewer.get("reviewer_identity") if isinstance(reviewer, dict) else None
    if isinstance(reviewer, dict) and not reviewer_identity:
        reviewer_identity = None

    def finish(applied: bool, reason: str, rule: str, mapping_stored=None) -> dict:
        existing = ledger["decisions"].get(evidence_id) if evidence_id else None
        if applied and isinstance(existing, dict) and _same_submission(existing, submission, reviewer_identity, timestamp):
            return {
                "applied": True,
                "identity_changed": False,
                "reason": "IDEMPOTENT_REPLAY",
                "policy_rule": existing.get("policy_rule"),
                "identity_status_before": before,
                "identity_status_after": UNASSESSED,
                "audit_record_id": existing.get("audit_record_id"),
                "evidence_id": evidence_id,
            }
        if (
            applied
            and evidence_id
            and isinstance(existing, dict)
            and existing.get("applied") is True
            and not _same_submission(existing, submission, reviewer_identity, timestamp)
        ):
            reason = "DUPLICATE_CONFLICT"
            rule = "DUPLICATE_CONFLICT"
            applied = False
            mapping_stored = existing.get("mapping_decision")
        record = {
            "audit_record_id": _audit_id(ledger),
            "evidence_id": evidence_id,
            "mapping_decision": mapping if mapping in MAPPING_DECISIONS else mapping,
            "identity_decision": identity_decision,
            "reviewer_identity": reviewer_identity if applied else None,
            "timestamp": timestamp if applied else None,
            "rationale": rationale if isinstance(rationale, str) and rationale.strip() else None,
            "supporting_observations": {
                "phase13_review_outcome": None if candidate is None else candidate.get("phase13_review_outcome"),
                "visible_identity_text": None if candidate is None else list(candidate.get("visible_identity_text") or []),
                "mapped_table_label": None if candidate is None else candidate.get("mapped_table_label"),
            },
            "identity_status_before": before,
            "identity_status_after": UNASSESSED,
            "policy_rule": rule,
            "source_pdf_sha256": None if candidate is None else candidate.get("source_pdf_sha256"),
            "applied": applied,
            "reason": reason,
        }
        ledger["audit"].append(record)
        if applied and evidence_id:
            ledger["decisions"][evidence_id] = {
                "evidence_id": evidence_id,
                "mapping_decision": mapping_stored,
                "identity_decision": None,
                "identity_status": UNASSESSED,
                "rationale": rationale,
                "reviewer_identity": reviewer_identity,
                "timestamp": timestamp,
                "audit_record_id": record["audit_record_id"],
                "policy_rule": rule,
                "applied": True,
            }
        return {
            "applied": applied,
            "identity_changed": False,
            "reason": reason,
            "policy_rule": rule,
            "identity_status_before": before,
            "identity_status_after": UNASSESSED,
            "audit_record_id": record["audit_record_id"],
            "evidence_id": evidence_id,
        }

    if candidate is None or mapping not in MAPPING_DECISIONS:
        return finish(False, "INVALID_DECISION", "INVALID_DECISION")
    if not reviewer_identity:
        return finish(False, "AUTHORIZED_REVIEWER_REQUIRED", "AUTHORIZED_REVIEWER_REQUIRED")
    if not timestamp:
        return finish(False, "INCOMPLETE_AUDIT", "INCOMPLETE_AUDIT")
    if not isinstance(rationale, str) or not rationale.strip():
        return finish(False, "INCOMPLETE_AUDIT", "INCOMPLETE_AUDIT")
    if mapping == ACCEPT_MAPPING and (
        candidate.get("ambiguous_candidate") or candidate.get("phase13_unique_table_mapping") is not True
    ):
        return finish(False, "AMBIGUITY_REQUIRES_INDEPENDENT_EVIDENCE", "AMBIGUITY_REQUIRES_INDEPENDENT_EVIDENCE")
    if identity_decision == CONFIRM_IDENTITY:
        return finish(False, "MISSING_TABLE_LEVEL_PROMOTION_RULE", "MISSING_TABLE_LEVEL_PROMOTION_RULE")
    rule = "MAPPING_DOES_NOT_CONFIRM_IDENTITY" if mapping == ACCEPT_MAPPING else "UNASSESSED_PRESERVED"
    return finish(True, "RECORDED", rule, mapping_stored=mapping)


def policy_validation(queue: dict) -> dict:
    candidates = []
    for item in queue.get("candidates") or []:
        candidates.append({
            "evidence_id": item.get("evidence_id"),
            "identity_status": UNASSESSED,
            "identity_change_allowed": False,
            "mapping_acceptance_confirms_identity": False,
            "ambiguous_candidate": bool(item.get("ambiguous_candidate")),
            "reason": "INSUFFICIENT_TABLE_IDENTITY_EVIDENCE",
            "policy_rule": "MISSING_TABLE_LEVEL_PROMOTION_RULE",
        })
    return {
        "version": PHASE14_VERSION,
        "authorized_reviewer_available": False,
        "missing_identity_rule": queue.get("missing_identity_rule") or MISSING_PROMOTION_RULE,
        "insufficient_identity_evidence": [
            "package_study_id",
            "filename",
            "supplement_doi",
            "page_order",
            "proximity",
            "supplementary_table_label",
            "CADLY2 investigators",
        ],
        "mapping_does_not_confirm_identity": True,
        "identity_changes_applied": 0,
        "candidates": candidates,
    }


def pending_decisions(queue: dict) -> dict:
    return {
        "schema": "phase14-reviewer-decision-1",
        "version": PHASE14_VERSION,
        "qualified_reviewer": None,
        "decisions_recorded": 0,
        "identity_changes": 0,
        "entries": [
            {
                "evidence_id": item.get("evidence_id"),
                "mapping_decision": None,
                "identity_decision": None,
                "status": PENDING,
                "identity_status_before": UNASSESSED,
                "identity_status_after": UNASSESSED,
                "reviewer_identity": None,
                "timestamp": None,
                "rationale": None,
                "source_pdf_sha256": item.get("source_pdf_sha256"),
                "audit_record_id": None,
                "policy_rule": "AUTHORIZED_REVIEWER_REQUIRED",
            }
            for item in queue.get("candidates") or []
        ],
    }


def render_review_interface(queue_path: Path | None = None) -> None:
    """Show the prepared queue on the Review screen. Submission cannot authorize itself."""
    import streamlit as st

    path = queue_path or QUEUE_PATH
    st.markdown('<div class="pip-sec">Oncology table identity</div>', unsafe_allow_html=True)
    if authenticated_reviewer() is None:
        st.warning(
            "An authorized reviewer is required. No authenticated reviewer mechanism is available, "
            "so identity-changing decisions cannot be accepted."
        )
    if not path.exists():
        st.caption("The Phase 14 review queue has not been prepared.")
        return
    queue = json.loads(path.read_text(encoding="utf-8"))
    st.caption(
        f"{queue.get('candidate_count', 0)} candidates. Mapping and study identity are separate. "
        "CSR status remains REVIEW_REQUIRED."
    )
    ledger = st.session_state.setdefault("phase14_ledger", empty_ledger())
    for item in queue.get("candidates") or []:
        evidence_id = item.get("evidence_id")
        label = item.get("mapped_table_label") or (
            item.get("visible_table_labels") or ["No supplementary title on this page"]
        )[0]
        with st.expander(f"{evidence_id} · page {item.get('source_page')} · {label}"):
            st.markdown(
                f"**PDF:** `{item.get('document_name') or ''}`  \n"
                f"**SHA-256:** `{item.get('source_pdf_sha256') or ''}`  \n"
                f"**Identity status:** `{item.get('identity_status')}`  \n"
                f"**Phase 13:** `{item.get('phase13_review_outcome')}`"
            )
            image = item.get("source_page_image")
            if image and Path(image).exists():
                st.image(image)
            identity_text = item.get("visible_identity_text") or ["none on this page"]
            st.markdown("**Visible identity text:** " + "; ".join(identity_text))
            st.markdown("**Provenance**")
            st.json(item.get("provenance") or {})
            st.caption(item.get("source_text", {}).get("ambiguity_or_missing_evidence") or "")
            if item.get("ambiguous_candidate"):
                st.caption("This candidate stays ambiguous. Row order is not evidence.")
            if item.get("mapping_observation_only"):
                st.caption("The 6a label is a mapping observation. It does not establish study identity.")
            choice = st.selectbox(
                "Mapping decision",
                ["", *MAPPING_DECISIONS],
                key=f"phase14_mapping_{evidence_id}",
            )
            rationale = st.text_area("Rationale", key=f"phase14_rationale_{evidence_id}")
            if st.button("Submit decision", key=f"phase14_submit_{evidence_id}"):
                result = apply_decision(
                    queue,
                    ledger,
                    {
                        "evidence_id": evidence_id,
                        "mapping_decision": choice,
                        "identity_decision": None,
                        "rationale": rationale,
                    },
                    reviewer=authenticated_reviewer(),
                    timestamp=None,
                )
                st.warning(f"{result['reason']}. Identity status remains {result['identity_status_after']}.")
