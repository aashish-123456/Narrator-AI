"""Evidence coverage, source gaps, and review eligibility.

Eligibility is a precondition. It does not set accepted_for_population and
does not authorize a CSR. A fixture reviewer is not an authenticated principal.
"""
from __future__ import annotations

import json

import csr_content_quality as quality
import csr_phase15_reviewer_authorization as phase15
import csr_section_review as section_review

VERSION = "CSR_EVIDENCE_COVERAGE_V1"
STAGES = (
    "NO_DOCUMENT_SUPPLIED",
    "EXTRACTION_FAILED",
    "EVIDENCE_NOT_FOUND",
    "NOT_MAPPED",
    "INSUFFICIENT_OR_CONTRADICTORY",
    "DRAFT_NOT_VALIDATED",
    "EVIDENCE_MAPPED",
    "AWAITING_REVIEWER",
    "REVIEWER_ACCEPTED",
    "REVIEWER_REJECTED",
    "EXPLICITLY_NOT_APPLICABLE",
)


def _same_study(row: dict, study_id: str) -> bool:
    return bool(row.get("study_id")) and row.get("study_id") == study_id


def _targets(row: dict) -> list[str]:
    return [str(value) for value in (row.get("heading_numbers") or [])]


def classify_section(*, study_id: str, section: dict, evidence_rows: list[dict],
                     draft_text: str = "", sources: list[dict] | None = None,
                     review_event: dict | None = None,
                     unresolved_conflicts: list[dict] | None = None) -> dict:
    """One mutually exclusive coverage stage for one heading."""
    number = str(section.get("heading_number") or "")
    assigned = [row for row in evidence_rows or [] if _same_study(row, study_id) and number in _targets(row)]
    unmapped = [
        row for row in evidence_rows or []
        if _same_study(row, study_id) and row.get("full_text") and not _targets(row)
    ]
    foreign = [row for row in evidence_rows or [] if row.get("study_id") and row.get("study_id") != study_id and number in _targets(row)]
    ages = set()
    for row in assigned:
        ages.update(quality._age_tokens(row.get("full_text") or ""))
    findings = quality.validate_narrative(draft_text, assigned) if draft_text else []
    if any(row.get("applicability") == "NOT_APPLICABLE" for row in assigned):
        stage = "EXPLICITLY_NOT_APPLICABLE"
    elif any(row.get("extraction_status") == "FAILED" for row in assigned):
        stage = "EXTRACTION_FAILED"
    elif len(ages) > 1 or _conflict_targets(number, unresolved_conflicts):
        stage = "INSUFFICIENT_OR_CONTRADICTORY"
    elif not assigned and not (sources or []):
        stage = "NO_DOCUMENT_SUPPLIED"
    elif not assigned and unmapped:
        stage = "NOT_MAPPED"
    elif not assigned:
        stage = "EVIDENCE_NOT_FOUND" if sources else "NO_DOCUMENT_SUPPLIED"
    elif draft_text and findings:
        stage = "DRAFT_NOT_VALIDATED"
    elif review_event and review_event.get("reviewer_authenticated") and review_event.get("action") == "APPROVE_SECTION_SCOPE" and not review_event.get("stale"):
        stage = "REVIEWER_ACCEPTED"
    elif review_event and review_event.get("action") in {"REJECT_CANDIDATE", "REQUEST_REVISION"} and not review_event.get("stale"):
        stage = "REVIEWER_REJECTED"
    elif draft_text:
        stage = "AWAITING_REVIEWER"
    else:
        stage = "EVIDENCE_MAPPED"
    if foreign and stage == "AWAITING_REVIEWER" and not assigned:
        stage = "NO_DOCUMENT_SUPPLIED"
    location = _locations(assigned)
    return {
        "study_id": study_id,
        "section_id": section.get("section_id") or number,
        "heading_number": number,
        "heading_text": section.get("heading_text") or section.get("heading_title") or "",
        "coverage_stage": stage,
        "required_evidence_categories": list(section.get("required_evidence_types") or section.get("expected_source_types") or []),
        "expected_source_types": list(section.get("expected_source_types") or []),
        "assigned_sources": sorted({row.get("document_name") or "" for row in assigned if row.get("document_name")}),
        "evidence_ids": [row.get("evidence_id") for row in assigned],
        "source_locations": location,
        "extraction_status": "FAILED" if stage == "EXTRACTION_FAILED" else ("PARSED" if assigned else "NOT_RUN"),
        "mapping_status": "MAPPED" if assigned else ("UNMAPPED" if unmapped else "NONE"),
        "draft_status": "PRESENT" if draft_text else "ABSENT",
        "validation_status": "FAILED" if findings else ("NOT_RUN" if not draft_text else "PASSED"),
        "review_status": stage if stage in {"REVIEWER_ACCEPTED", "REVIEWER_REJECTED", "AWAITING_REVIEWER"} else "NOT_REVIEWED",
        "blocking_reasons": [stage] if stage not in {"REVIEWER_ACCEPTED", "EXPLICITLY_NOT_APPLICABLE"} else [],
        "next_action": _next_action(stage),
        "foreign_evidence_excluded": [row.get("evidence_id") for row in foreign],
        "accepted_for_population": False,
        "populated": False,
        "validation_findings": findings,
    }


def _locations(rows: list[dict]) -> list[str]:
    found = []
    for row in rows:
        page = row.get("page_number")
        sheet = row.get("sheet") or row.get("source_location")
        if page:
            found.append(f"{row.get('evidence_id')}: page {page}")
        elif sheet:
            found.append(f"{row.get('evidence_id')}: {sheet}")
        else:
            found.append(f"{row.get('evidence_id')}: location unavailable")
    return found


def _next_action(stage: str) -> str:
    return {
        "NO_DOCUMENT_SUPPLIED": "Supply the missing source for this section.",
        "EXTRACTION_FAILED": "Repair extraction for the supplied source. Do not treat empty text as zero events.",
        "EVIDENCE_NOT_FOUND": "The supplied documents do not contain evidence for this heading.",
        "NOT_MAPPED": "Map the relevant same-study evidence before drafting.",
        "INSUFFICIENT_OR_CONTRADICTORY": "Keep the conflict unresolved until authorized reconciliation.",
        "DRAFT_NOT_VALIDATED": "Correct the draft. Do not send it for acceptance.",
        "EVIDENCE_MAPPED": "Draft only from the mapped evidence. Do not treat the mapping as acceptance.",
        "AWAITING_REVIEWER": "Authenticated review is required. Eligibility is not acceptance.",
        "REVIEWER_ACCEPTED": "Acceptance is recorded for this version only.",
        "REVIEWER_REJECTED": "Revise the draft and submit the new version.",
        "EXPLICITLY_NOT_APPLICABLE": "Keep the N/A scope limited to the supporting source.",
    }.get(stage, "Review the section.")


def _conflict_targets(number: str, conflicts: list[dict] | None) -> bool:
    for item in conflicts or []:
        headings = [str(value) for value in (item.get("heading_numbers") or [])]
        if number in headings:
            return True
    return False


def coverage_for_study(*, study_id: str, sections: list[dict], evidence_rows: list[dict],
                       drafts: list[dict] | None = None, sources: list[dict] | None = None,
                       review_events: list[dict] | None = None,
                       unresolved_conflicts: list[dict] | None = None) -> list[dict]:
    by_heading = {str(item.get("heading_number")): item.get("text") or "" for item in drafts or []}
    events = {}
    for event in review_events or []:
        if event.get("study_id") == study_id:
            events[str(event.get("heading_number"))] = event
    return [
        classify_section(
            study_id=study_id,
            section=section,
            evidence_rows=evidence_rows,
            draft_text=by_heading.get(str(section.get("heading_number")), ""),
            sources=sources,
            review_event=events.get(str(section.get("heading_number"))),
            unresolved_conflicts=unresolved_conflicts,
        )
        for section in sections or []
    ]


def summarize_coverage(rows: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for row in rows or []:
        stage = row.get("coverage_stage") or "UNKNOWN"
        counts[stage] = counts.get(stage, 0) + 1
    return {"mutually_exclusive": True, "total": sum(counts.values()), "counts": counts, "populated": 0}


def source_gaps(rows: list[dict]) -> list[dict]:
    gaps = []
    for row in rows or []:
        if row.get("coverage_stage") not in {"NO_DOCUMENT_SUPPLIED", "EXTRACTION_FAILED", "EVIDENCE_NOT_FOUND", "NOT_MAPPED"}:
            continue
        categories = list(row.get("expected_source_types") or [])
        if row.get("coverage_stage") in {"NO_DOCUMENT_SUPPLIED", "EVIDENCE_NOT_FOUND"} and not categories:
            continue
        gaps.append({
            "study": row.get("study_id"),
            "section": row.get("heading_number"),
            "missing_evidence_category": ", ".join(categories) if categories else row.get("coverage_stage"),
            "why_required": (
                "Heading contract expects " + ", ".join(categories) + "."
                if categories else "Extraction of a supplied source failed."
            ),
            "current_evidence": ";".join(row.get("evidence_ids") or []) or "none",
            "affected_outputs": "narrative, tables, and synopsis fields that depend on this heading",
            "suggested_next_action": row.get("next_action"),
            "status": row.get("coverage_stage"),
        })
    return gaps


def associate_source(existing: list[dict], incoming: dict, *, study_id: str) -> dict:
    """Register a source only for its own study. Do not replace a different version silently."""
    if incoming.get("study_id") != study_id:
        return {"accepted": False, "reason": "STUDY_MISMATCH", "records": list(existing or [])}
    key = (incoming.get("document_name"), incoming.get("document_version"), incoming.get("sha256"))
    for row in existing or []:
        same = (row.get("document_name"), row.get("document_version"), row.get("sha256")) == key
        if same:
            return {"accepted": False, "reason": "ALREADY_REGISTERED", "records": list(existing)}
        if row.get("document_name") == incoming.get("document_name") and row.get("sha256") != incoming.get("sha256"):
            return {"accepted": False, "reason": "VERSION_CONFLICT_PRESERVED", "records": list(existing) + [incoming]}
    return {"accepted": True, "reason": "REGISTERED", "records": list(existing or []) + [incoming]}


def review_packet(coverage: dict, evidence_rows: list[dict], draft: dict | None) -> dict:
    """Packet for a reviewer. Source text stays separate from generated text."""
    ids = set(coverage.get("evidence_ids") or [])
    excerpts = []
    for row in evidence_rows or []:
        if row.get("evidence_id") not in ids:
            continue
        location = next(
            (item for item in coverage.get("source_locations") or [] if str(item).startswith(str(row.get("evidence_id")) + ":")),
            "location unavailable",
        )
        excerpts.append({
            "evidence_id": row.get("evidence_id"),
            "text": row.get("full_text") or "",
            "document_name": row.get("document_name") or "",
            "document_version": row.get("document_version") or "unavailable",
            "location": location,
            "origin": "source",
        })
    text = (draft or {}).get("text") or ""
    return {
        "study_id": coverage.get("study_id"),
        "section_id": coverage.get("section_id"),
        "heading_number": coverage.get("heading_number"),
        "generated_text": text,
        "generated_origin": (draft or {}).get("candidate_kind") or "none",
        "source_excerpts": excerpts,
        "conflicts": coverage.get("coverage_stage") == "INSUFFICIENT_OR_CONTRADICTORY",
        "validation_findings": coverage.get("validation_findings") or [],
        "missing": coverage.get("coverage_stage") in {"NO_DOCUMENT_SUPPLIED", "EVIDENCE_NOT_FOUND", "EXTRACTION_FAILED"},
        "eligible_for_acceptance": False,
        "eligibility_reason": coverage.get("next_action"),
        "accepted_for_population": False,
    }


def eligibility(coverage: dict, *, authenticated: bool) -> dict:
    """Precondition only. Never authorizes population."""
    stage = coverage.get("coverage_stage")
    ready = stage == "AWAITING_REVIEWER" and authenticated
    return {
        "study_id": coverage.get("study_id"),
        "section_id": coverage.get("section_id"),
        "heading_number": coverage.get("heading_number"),
        "coverage_stage": stage,
        "authenticated_reviewer": authenticated,
        "eligible_to_request_review": stage in {"AWAITING_REVIEWER", "INSUFFICIENT_OR_CONTRADICTORY", "EXPLICITLY_NOT_APPLICABLE"},
        "eligible_for_population": False,
        "accepted_for_population": False,
        "populated": False,
        "missing_prerequisites": [] if ready else [stage if not authenticated else "AUTHENTICATED_REVIEWER_REQUIRED"],
        "authorizes_population": False,
    }


def apply_review(ledger: dict, item: dict, action: str, *, reviewer: dict, rationale: str,
                 presented_candidate_hash: str, presented_evidence_hash: str, now: str) -> dict:
    """Delegate to the existing fail-closed review ledger."""
    current = None
    for event in (ledger or {}).get("events") or []:
        if event.get("section_id") == item.get("section_id") and event.get("persisted"):
            current = event
    if current and current.get("action") == action and current.get("candidate_hash") == presented_candidate_hash and current.get("evidence_hash") == presented_evidence_hash:
        return {"persisted": False, "applied": False, "reason": "IDEMPOTENT_REPLAY", "accepted_for_population": False, "event": current}
    result = section_review.decide(
        ledger, item, action, reviewer=reviewer, rationale=rationale,
        presented_candidate_hash=presented_candidate_hash,
        presented_evidence_hash=presented_evidence_hash, now=now,
    )
    result["accepted_for_population"] = False
    return result


def reprocess_effect(prior_event: dict, *, new_candidate_hash: str, new_evidence_hash: str) -> dict:
    """A changed candidate or evidence version suspends the prior decision."""
    stale = (
        prior_event.get("candidate_hash") != new_candidate_hash
        or prior_event.get("evidence_hash") != new_evidence_hash
    )
    return {
        "prior_event_id": prior_event.get("event_id"),
        "stale": stale,
        "accepted_for_population": False,
        "required_action": "Review the new version." if stale else "No content change.",
    }


def render_workspace(report: dict | None) -> None:
    """Show coverage without a completion percentage. Buttons are not the security control."""
    import streamlit as st

    auth = phase15.auth_configuration_status()
    if not auth.get("operational"):
        st.error("Authenticated review is BLOCKED_NOT_CONFIGURED. Decisions fail closed.")
    if not report:
        st.info("No evidence-coverage package is loaded.")
        return
    counts = (report.get("summary") or {}).get("counts") or {}
    st.markdown("**Evidence coverage**")
    st.caption("Counts are mutually exclusive stages. They are not a completion percentage.")
    st.json(counts)
    gaps = report.get("gaps") or []
    if gaps:
        st.warning(f"{len(gaps)} source gaps. Missing documents are not failed extractions.")
        st.dataframe(gaps, use_container_width=True)
    rows = report.get("rows") or []
    st.dataframe(
        [{
            "study": row.get("study_id"),
            "section": row.get("heading_number"),
            "stage": row.get("coverage_stage"),
            "evidence": len(row.get("evidence_ids") or []),
            "next": row.get("next_action"),
        } for row in rows],
        use_container_width=True,
    )


def oidc_readiness() -> dict:
    """Operational status without secret values."""
    import csr_production_security as production_security

    status = phase15.auth_configuration_status()
    posture = production_security.assess()
    issuer_ok = any(row["control"] == "issuer_https" and row["status"] == "PASS" for row in posture["controls"])
    audience_ok = any(row["control"] == "audience" and row["status"] == "PASS" for row in posture["controls"])
    return {
        "mechanism": "streamlit_oidc",
        "operational": status.get("operational"),
        "production_ready": posture["production_ready"],
        "production_reason": posture["reason"],
        "authlib_installed": status.get("authlib_installed"),
        "settings": status.get("oidc_settings"),
        "redirect_uri": status.get("redirect_uri"),
        "required_role": phase15.REVIEWER_ROLE,
        "issuer_validation": "CONFIGURED" if issuer_ok else "NOT_CONFIGURED",
        "audience_validation": "CONFIGURED" if audience_ok else "NOT_CONFIGURED",
        "token_expiry": "principal_from_claims rejects expired exp",
        "typed_name_accepted": False,
        "secrets_in_report": False,
        "end_to_end_oidc": "READY" if posture["production_ready"] else "BLOCKED",
        "blocker": status.get("blocker"),
        "accepted_for_population": False,
    }


def dump_json(path, payload) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
