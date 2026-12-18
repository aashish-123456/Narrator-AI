"""Section-level CSR review. Decisions are not population and not CSR approval.

POPULATED remains the population-gate outcome. A review action records a
section decision for one candidate version and one evidence version. Authenticated
review stays blocked until OIDC is configured. Synthetic fixtures are labeled
and cannot approve the oncology CSR.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import csr_phase15_reviewer_authorization as phase15
import csr_production_security as production_security

WORKFLOW_VERSION = "CSR_SECTION_REVIEW_V1"
GENESIS = "CSR_SECTION_REVIEW_GENESIS"
SYNTHETIC_ROLE = "synthetic_fixture_reviewer"
AUTHENTICATED_ROLE = phase15.REVIEWER_ROLE
ACTIONS = {
    "APPROVE_SECTION_SCOPE",
    "REJECT_CANDIDATE",
    "REQUEST_REVISION",
    "MARK_NOT_APPLICABLE",
    "ESCALATE_CONFLICT",
}


def content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def evidence_version(evidence_ids: list, texts: dict) -> str:
    body = [{"evidence_id": item, "text": texts.get(item) or ""} for item in sorted(evidence_ids or [])]
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()


def _canonical(event: dict) -> str:
    body = {key: event[key] for key in sorted(event) if key != "event_hash"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"))


def _link(previous_hash: str, event: dict) -> str:
    return hashlib.sha256((previous_hash + _canonical(event)).encode("utf-8")).hexdigest()


def new_ledger() -> dict:
    return {"version": WORKFLOW_VERSION, "genesis": GENESIS, "events": []}


def verify_ledger(ledger: dict) -> dict:
    """Recompute the hash chain. A changed or missing event fails the check."""
    events = list((ledger or {}).get("events") or [])
    previous = GENESIS
    for index, event in enumerate(events):
        if event.get("previous_hash") != previous:
            return {"intact": False, "reason": "BROKEN_LINK", "index": index}
        expected = _link(previous, event)
        if event.get("event_hash") != expected:
            return {"intact": False, "reason": "HASH_MISMATCH", "index": index}
        previous = expected
    return {"intact": True, "reason": "INTACT", "event_count": len(events), "head": previous}


def build_queue_item(section: dict, *, study_id: str, package_id: str, evidence_text: dict, model_identifier: str = "") -> dict:
    selected = list(section.get("selected_evidence_ids") or [])
    candidate = section.get("candidate_text") or ""
    return {
        "study_id": study_id,
        "package_id": package_id,
        "section_id": section.get("section_id"),
        "heading_number": section.get("heading_number"),
        "heading_text": section.get("heading_text"),
        "population_status": section.get("population_status"),
        "candidate_text": candidate,
        "candidate_kind": section.get("candidate_kind") or "generated_wording",
        "candidate_hash": content_hash(candidate),
        "evidence_ids": selected,
        "evidence_text": {item: evidence_text.get(item) or "" for item in selected},
        "evidence_hash": evidence_version(selected, evidence_text),
        "evidence_study_ids": list(section.get("evidence_study_ids") or []),
        "conflicts": list(section.get("conflicts") or []),
        "missing_evidence": list(section.get("missing_evidence") or []),
        "validation_findings": list(section.get("validation_findings") or []),
        "source_not_applicable": section.get("population_status") == "NOT_APPLICABLE",
        "accepted_for_population": False,
        "inserted": False,
        "model_identifier": model_identifier or section.get("model_identifier") or "",
        "reviewer_approved": False,
        "approves_csr": False,
    }


def _current(ledger: dict, section_id: str) -> dict | None:
    found = None
    for event in ledger.get("events") or []:
        if event.get("section_id") == section_id and event.get("persisted"):
            found = event
    return found


def queue_view(items: list[dict], ledger: dict, *, status: str = "", missing: bool = False, conflicts: bool = False, review_state: str = "") -> list[dict]:
    rows = []
    for item in items:
        decision = _current(ledger, item.get("section_id"))
        fresh = bool(decision) and decision.get("candidate_hash") == item.get("candidate_hash") and decision.get("evidence_hash") == item.get("evidence_hash")
        state = "UNREVIEWED" if decision is None else ("CURRENT" if fresh else "STALE")
        row = {
            **item,
            "review_state": state,
            "last_action": None if decision is None else decision.get("action"),
            "open_conflicts": len(item.get("conflicts") or []),
            "candidate_current": state != "STALE",
        }
        if status and row["population_status"] != status:
            continue
        if missing and not row["missing_evidence"]:
            continue
        if conflicts and not row["conflicts"]:
            continue
        if review_state and row["review_state"] != review_state:
            continue
        rows.append(row)
    return rows


def _principal(reviewer: dict, *, now: int) -> dict | None:
    """Resolve a reviewer. A synthetic fixture is never an authenticated principal."""
    if not isinstance(reviewer, dict):
        return None
    if reviewer.get("kind") == "synthetic_fixture":
        identity = reviewer.get("reviewer_identity") or ""
        if not str(identity).startswith("fixture:"):
            return None
        return {"reviewer_identity": identity, "role": SYNTHETIC_ROLE, "authenticated": False, "kind": "synthetic_fixture"}
    if reviewer.get("kind") == "authenticated":
        if not phase15.auth_configuration_status()["operational"]:
            return None
        principal = phase15.principal_from_claims(reviewer.get("claims"), now=now)
        if principal is None:
            return None
        principal["authenticated"] = True
        principal["kind"] = "authenticated"
        return principal
    return None


def decide(ledger: dict, item: dict, action: str, *, reviewer: dict, rationale: str, presented_candidate_hash: str, presented_evidence_hash: str, now: str) -> dict:
    """Append one review event, or leave the ledger unchanged when the action fails."""
    prior = _current(ledger, item.get("section_id"))
    failure = {
        "persisted": False, "applied": False, "approves_csr": False, "accepted_for_population": False,
        "prior_event_id": None if prior is None else prior.get("event_id"),
        "action": action,
    }
    if isinstance(reviewer, dict) and reviewer.get("kind") == "authenticated":
        verdict = production_security.authenticate(reviewer.get("claims"), now=_timestamp_epoch(now))
        if not verdict["accepted"]:
            failure["reason"] = verdict["reason"]
            return failure
        principal = verdict["principal"]
    else:
        principal = _principal(reviewer, now=_timestamp_epoch(now))
    if principal is None:
        failure["reason"] = "REVIEWER_NOT_AUTHORIZED"
        return failure
    if action not in ACTIONS:
        failure["reason"] = "UNKNOWN_ACTION"
        return failure
    if not str(rationale or "").strip():
        failure["reason"] = "RATIONALE_REQUIRED"
        return failure
    if presented_candidate_hash != item.get("candidate_hash") or presented_evidence_hash != item.get("evidence_hash"):
        failure["reason"] = "STALE_DECISION"
        failure["prior_preserved"] = True
        return failure
    studies = [value for value in item.get("evidence_study_ids") or [] if value]
    if studies and any(value != item.get("study_id") for value in studies):
        failure["reason"] = "STUDY_MISMATCH"
        return failure
    if action == "APPROVE_SECTION_SCOPE":
        if item.get("population_status") == "NOT_APPLICABLE" or item.get("source_not_applicable"):
            failure["reason"] = "NOT_APPLICABLE_IS_NOT_APPROVAL"
            return failure
        if item.get("population_status") == "BLOCKED_MISSING_EVIDENCE" or item.get("missing_evidence"):
            failure["reason"] = "REQUIRED_EVIDENCE_MISSING"
            return failure
        if item.get("conflicts") or item.get("validation_findings"):
            failure["reason"] = "UNRESOLVED_VALIDATION"
            return failure
    if action == "MARK_NOT_APPLICABLE" and not item.get("source_not_applicable"):
        failure["reason"] = "NOT_APPLICABLE_NOT_SUPPORTED"
        return failure
    events = ledger.setdefault("events", [])
    previous_hash = events[-1]["event_hash"] if events else GENESIS
    event = {
        "event_id": f"REV-{len(events) + 1:06d}",
        "workflow_version": WORKFLOW_VERSION,
        "study_id": item.get("study_id"),
        "package_id": item.get("package_id"),
        "section_id": item.get("section_id"),
        "heading_number": item.get("heading_number"),
        "heading_text": item.get("heading_text"),
        "candidate_hash": item.get("candidate_hash"),
        "evidence_ids": list(item.get("evidence_ids") or []),
        "evidence_hash": item.get("evidence_hash"),
        "reviewer_identity": principal["reviewer_identity"],
        "reviewer_role": principal["role"],
        "reviewer_authenticated": principal["authenticated"],
        "synthetic_fixture": principal["kind"] == "synthetic_fixture",
        "timestamp": now,
        "action": action,
        "rationale": rationale.strip(),
        "validation_findings": list(item.get("validation_findings") or []),
        "conflicts": list(item.get("conflicts") or []),
        "prior_event_id": None if prior is None else prior.get("event_id"),
        "previous_hash": previous_hash,
        "resulting_status": _resulting_status(action),
        "scope": "section",
        "approves_csr": False,
        "accepted_for_population": False,
        "persisted": True,
    }
    event["event_hash"] = _link(previous_hash, event)
    events.append(event)
    check = verify_ledger(ledger)
    if not check["intact"]:
        events.pop()
        failure["reason"] = "LEDGER_NOT_INTACT"
        return failure
    return {"persisted": True, "applied": True, "event": event, "approves_csr": False, "accepted_for_population": False, "reason": "RECORDED"}


def _resulting_status(action: str) -> str:
    return {
        "APPROVE_SECTION_SCOPE": "SECTION_REVIEW_APPROVED",
        "REJECT_CANDIDATE": "SECTION_REVIEW_REJECTED",
        "REQUEST_REVISION": "REVISION_REQUESTED",
        "MARK_NOT_APPLICABLE": "NOT_APPLICABLE",
        "ESCALATE_CONFLICT": "ESCALATED",
    }[action]


def _timestamp_epoch(stamp: str) -> int:
    try:
        parsed = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return 0
    return int(parsed.timestamp())


def render_review_queue(items: list[dict] | None = None, ledger: dict | None = None) -> None:
    """Show the section queue inside the existing Review page. No login is invented."""
    import streamlit as st

    st.warning("Synthetic-study records are test artifacts and are not real clinical evidence. A fixture reviewer is not an authenticated clinical approval.")
    auth = phase15.auth_configuration_status()
    if not auth["operational"]:
        st.info("Authenticated review is BLOCKED_NOT_CONFIGURED. Production OIDC is not operational.")
    if not items:
        st.markdown("No section package is loaded in this session.")
        return
    status = st.selectbox("Population status", ["", "REVIEW_REQUIRED", "NOT_APPLICABLE", "BLOCKED_MISSING_EVIDENCE", "FAILED_VALIDATION", "POPULATED"])
    review_state = st.selectbox("Review state", ["", "UNREVIEWED", "CURRENT", "STALE"])
    missing_only = st.checkbox("Missing evidence only")
    conflict_only = st.checkbox("Unresolved conflicts only")
    rows = queue_view(items, ledger or new_ledger(), status=status, missing=missing_only, conflicts=conflict_only, review_state=review_state)
    st.dataframe(
        [{
            "section": row.get("heading_number"),
            "heading": row.get("heading_text"),
            "status": row.get("population_status"),
            "evidence": len(row.get("evidence_ids") or []),
            "findings": len(row.get("validation_findings") or []),
            "conflicts": row.get("open_conflicts"),
            "review": row.get("review_state"),
            "last_action": row.get("last_action") or "",
            "current": row.get("candidate_current"),
        } for row in rows],
        use_container_width=True,
    )
    if not rows:
        return
    labels = [f"{row.get('heading_number')} {row.get('heading_text')}" for row in rows]
    choice = st.selectbox("Section", range(len(rows)), format_func=lambda index: labels[index])
    row = rows[choice]
    left, right = st.columns(2)
    with left:
        st.markdown("**Generated wording**")
        st.text(row.get("candidate_text") or "(no candidate)")
        st.caption("This text is generated wording, not source evidence.")
    with right:
        st.markdown("**Source evidence**")
        for evidence_id, text in (row.get("evidence_text") or {}).items():
            st.markdown(f"`{evidence_id}`")
            st.text(text or "(no source text)")
    if row.get("conflicts"):
        st.error("Unresolved conflict: " + ", ".join(row["conflicts"]))
