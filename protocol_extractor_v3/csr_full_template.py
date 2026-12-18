"""Full-template population over the existing post-extraction assembly path.

This module does not extract PDFs and does not approve a section. A model call
happens only for a ready packet whose selected evidence has not already been
sent. accepted_for_population stays false.
"""
from __future__ import annotations

import re

import csr_heading_match as heading_match
import csr_post_extraction as post

FINAL_STATUSES = {
    "POPULATED",
    "PARTIAL",
    "BLOCKED_MISSING_EVIDENCE",
    "REVIEW_REQUIRED",
    "FAILED_VALIDATION",
    "NOT_APPLICABLE",
}


def _table_numbers(table: dict) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?%?", table.get("text") or ""))


def conflicting_tables(packet: dict) -> bool:
    """True when selected tables do not share the same observed numbers."""
    sets = [_table_numbers(table) for table in packet.get("tables") or []]
    sets = [item for item in sets if item]
    if len(sets) < 2:
        return False
    return set.union(*sets) != set.intersection(*sets)


def _signature(packet: dict) -> tuple:
    return tuple(sorted(row.get("evidence_id") or "" for row in packet.get("selection_reasons") or []))


def _final_status(packet: dict, draft: dict, validation: dict, *, drafted: bool) -> tuple[str, str]:
    findings = validation.get("findings") or []
    if findings:
        return "FAILED_VALIDATION", "Validation rejected the draft: " + ", ".join(findings)
    if packet.get("status") == "BLOCKED_MISSING_EVIDENCE":
        missing = ", ".join(packet.get("missing_evidence") or []) or "required evidence is absent"
        return "BLOCKED_MISSING_EVIDENCE", missing
    if drafted and draft.get("completed") and not findings:
        if draft.get("accepted_for_population"):
            return "POPULATED", "Validation passed and the population gate accepted the section."
        return "REVIEW_REQUIRED", "Validation passed. accepted_for_population is false, so the section is not approved."
    if draft.get("status") == "MODEL_TIMEOUT":
        return "REVIEW_REQUIRED", "The local model timed out. No replacement text was written."
    if draft.get("status") in {"MODEL_MISSING", "FAILED_CLOSED", "MODEL_INVALID"}:
        return "REVIEW_REQUIRED", draft.get("detail") or draft.get("status")
    if packet.get("status") == "REVIEW_REQUIRED":
        missing = ", ".join(packet.get("missing_evidence") or []) or "human review is required"
        return "REVIEW_REQUIRED", missing
    return "REVIEW_REQUIRED", packet.get("status") or "No approved population transition exists."


def _not_applicable_section(heading: dict, matched: dict, evidence: dict) -> dict:
    """An explicit source statement is not approval and is not a zero-event result."""
    return {
        "section_id": heading.get("section_id"),
        "heading_number": heading.get("heading_number"),
        "heading_text": heading.get("heading_text") or "",
        "matching_key": matched["matching_key"],
        "match_confidence": matched["confidence"],
        "match_rationale": matched["rationale"],
        "match_ambiguous": matched["ambiguous"],
        "evidence_study_ids": [evidence.get("study_id")],
        "reviewer_approved": False,
        "level": heading.get("level"),
        "parent_section_id": heading.get("parent_section_id"),
        "parent_number": heading.get("parent_number") or "",
        "order": heading.get("order"),
        "required_source_roles": [],
        "expected_source_types": [],
        "table_policy": "",
        "packet_status": "NOT_APPLICABLE",
        "selected_evidence_ids": [evidence.get("evidence_id")],
        "rejected_evidence_ids": [],
        "missing_evidence": [],
        "conflicts": [],
        "population_status": "NOT_APPLICABLE",
        "status_reason": "Source evidence explicitly marks this heading not applicable. It was not approved.",
        "validation_findings": [],
        "model_invoked": False,
        "model_completed": False,
        "model_identifier": "",
        "candidate_text": "",
        "claims": [],
        "accepted_for_population": False,
        "eligible_for_population": False,
        "output_placement": "",
    }


def _dedupe_rows(rows: list[dict]) -> list[dict]:
    """Keep the first row for an evidence id inside one study package."""
    seen: set[str] = set()
    kept = []
    for row in rows or []:
        identifier = str(row.get("evidence_id") or "")
        if identifier and identifier in seen:
            continue
        if identifier:
            seen.add(identifier)
        kept.append(row)
    return kept


def assess_sections(headings: list[dict], evidence_rows: list[dict], *, study_id: str) -> dict:
    """Assess every template heading. The model is not used to fill an empty section."""
    evidence_rows = _dedupe_rows(evidence_rows)
    evidence = post.normalize_evidence(evidence_rows)
    study_by_id = {row.get("evidence_id"): row.get("study_id") for row in evidence_rows}
    titles = [row.get("heading_text") or "" for row in headings]
    catalog = heading_match.template_catalog()
    seen: set[tuple] = set()
    sections = []
    calls = []
    for heading in headings:
        number = heading.get("heading_number") or heading.get("section_id") or ""
        title = heading.get("heading_text") or ""
        matched = heading_match.match_heading(title, heading.get("heading_number") or "", catalog)
        matching_key = matched["matching_key"]
        parent = heading.get("parent_number") or ""
        not_applicable = [
            row for row in evidence_rows
            if row.get("applicability") == "NOT_APPLICABLE"
            and str(row.get("heading_number") or "") == str(number)
            and (not row.get("study_id") or row.get("study_id") == study_id)
        ]
        if not_applicable:
            sections.append(_not_applicable_section(heading, matched, not_applicable[0]))
            continue
        siblings = [other for other in titles if other != title]
        contract = post.heading_contract(number, matching_key, parent)
        intent = post.heading_intent(contract, siblings)
        retrieved = post.retrieve(intent, evidence, study_id=study_id)
        packet = post.evidence_packet(contract, intent, retrieved)
        signature = _signature(packet)
        drafted = False
        reason = ""
        if conflicting_tables(packet):
            draft = post._deterministic_draft(packet)
            draft["model_invoked"] = False
            draft["accepted_for_population"] = False
            reason = "Selected tables disagree on observed numbers. The model was not called."
            packet = dict(packet)
            packet["status"] = "REVIEW_REQUIRED"
            packet["conflicts"] = [table.get("evidence_id") for table in packet.get("tables") or []]
        elif packet.get("status") != "READY_FOR_DRAFT":
            draft = post._deterministic_draft(packet)
            draft["model_invoked"] = False
            draft["accepted_for_population"] = False
        elif signature in seen:
            draft = post._deterministic_draft(packet)
            draft["model_invoked"] = False
            draft["accepted_for_population"] = False
            reason = "The same selected evidence was already sent for an earlier heading."
            packet = dict(packet)
            packet["status"] = "REVIEW_REQUIRED"
        else:
            seen.add(signature)
            draft = post.draft_section(packet)
            drafted = bool(draft.get("model_invoked"))
            calls.append({
                "section_id": heading.get("section_id"),
                "heading_text": title,
                "model_identifier": draft.get("model_identifier") or draft.get("configured_model"),
                "status": draft.get("status"),
                "attempted": draft.get("attempted"),
                "completed": draft.get("completed"),
                "detail": draft.get("detail"),
                "accepted_for_population": False,
            })
        validation = post.validate_candidate(packet, draft)
        if drafted and re.search(r"observed rates?:\s*none|zero events|no deaths|no serious adverse", draft.get("candidate_text") or "", re.I):
            validation = dict(validation)
            validation["findings"] = list(validation.get("findings") or []) + ["UNSUPPORTED_NEGATIVE_FINDING"]
        status, status_reason = _final_status(packet, draft, validation, drafted=drafted and not reason)
        if reason and status != "FAILED_VALIDATION":
            status_reason = reason
            if status == "POPULATED":
                status = "REVIEW_REQUIRED"
        if status not in FINAL_STATUSES:
            status = "REVIEW_REQUIRED"
        rejected = [item.get("evidence_id") for item in retrieved.get("rejected") or []]
        selected_ids = [row.get("evidence_id") for row in packet.get("selection_reasons") or []]
        sections.append({
            "section_id": heading.get("section_id"),
            "heading_number": heading.get("heading_number"),
            "heading_text": title,
            "matching_key": matching_key,
            "match_confidence": matched["confidence"],
            "match_rationale": matched["rationale"],
            "match_ambiguous": matched["ambiguous"],
            "evidence_study_ids": [study_by_id.get(identifier) for identifier in selected_ids],
            "reviewer_approved": False,
            "level": heading.get("level"),
            "parent_section_id": heading.get("parent_section_id"),
            "parent_number": parent,
            "order": heading.get("order"),
            "required_source_roles": contract.get("required_source_roles") or [],
            "expected_source_types": contract.get("expected_source_types") or [],
            "table_policy": contract.get("table_policy"),
            "packet_status": packet.get("status"),
            "selected_evidence_ids": [row.get("evidence_id") for row in packet.get("selection_reasons") or []],
            "rejected_evidence_ids": rejected,
            "missing_evidence": packet.get("missing_evidence") or [],
            "conflicts": packet.get("conflicts") or [],
            "population_status": status,
            "status_reason": status_reason,
            "validation_findings": validation.get("findings") or [],
            "model_invoked": bool(draft.get("model_invoked")),
            "model_completed": bool(draft.get("completed")),
            "model_identifier": draft.get("model_identifier") or draft.get("configured_model"),
            "candidate_text": draft.get("candidate_text") or "",
            "candidate_kind": "model_generated" if drafted else "deterministic_wording",
            "claims": (draft.get("claims") or []) if drafted else [],
            "accepted_for_population": False,
            "eligible_for_population": False,
            "output_placement": "",
        })
    counts: dict[str, int] = {}
    for section in sections:
        counts[section["population_status"]] = counts.get(section["population_status"], 0) + 1
    return {
        "study_id": study_id,
        "section_count": len(sections),
        "status_counts": counts,
        "model_calls_attempted": len(calls),
        "model_calls_completed": sum(1 for call in calls if call.get("completed")),
        "model_calls": calls,
        "sections": sections,
        "population_gate": "accepted_for_population remains false. A validated candidate is REVIEW_REQUIRED, not approved.",
    }
