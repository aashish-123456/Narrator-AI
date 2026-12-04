"""Pre-generation and post-render checks for one CSR package.

Critical findings block a final mark. The checker does not invent replacements.
"""
from __future__ import annotations

import re

_PLACEHOLDER_RE = re.compile(
    r"\b(TBD|TODO|lorem ipsum|\[insert|xxx+|to be (confirmed|completed)|not available — placeholder)\b",
    re.I,
)


def _finding(severity, code, message, *, heading="", evidence_id="", action="") -> dict:
    return {"severity": severity, "code": code, "message": message, "heading_id": heading,
            "evidence_id": evidence_id, "recommended_action": action}


def pre_generation_checks(*, registry, contracts: dict, decisions: dict,
                          abbreviation_qa: dict | None = None,
                          package_status: str = "") -> dict:
    """`decisions` is {heading_key: population decision dict with selected id lists}."""
    idx = {getattr(e, "evidence_id", ""): e for e in getattr(registry, "items", []) or []}
    study_id = getattr(registry, "study_id", "") or ""
    findings = []
    if package_status == "INVALID":
        findings.append(_finding("CRITICAL", "IDENTITY_INVALID",
                                 "Study package identity gate is INVALID.",
                                 action="Resolve foreign documents before generation."))
    if study_id == "" and package_status not in ("", "VALID"):
        findings.append(_finding("MAJOR", "IDENTITY_UNKNOWN",
                                 "Canonical study id is empty.",
                                 action="Confirm the protocol identity."))
    if not contracts:
        findings.append(_finding("CRITICAL", "CONTRACTS_MISSING",
                                 "No expected-content contracts were built.",
                                 action="Build the template tree before population."))
    abbr = abbreviation_qa or {}
    for name in abbr.get("conflicts") or []:
        findings.append(_finding("MAJOR", "ABBREVIATION_CONFLICT",
                                 f"Unresolved abbreviation conflict: {name}.",
                                 action="Human review must choose the meaning or keep both labeled."))
    for hid, decision in (decisions or {}).items():
        if decision is None:
            findings.append(_finding("MAJOR", "DECISION_MISSING", "No population decision.", heading=hid,
                                     action="Run retrieval and selection for this heading."))
            continue
        selected = _ids(decision)
        if not selected and decision.get("content_action") not in (None, "NOT_AVAILABLE", "INSERT_ARTIFACT_ONLY"):
            if (decision.get("validation") or {}).get("status") == "PASS" and not decision.get("review_required"):
                findings.append(_finding("MAJOR", "REQUIRED_CONTENT_UNMARKED",
                                         "Heading has neither selected evidence nor an explicit missing status.",
                                         heading=hid, action="Mark NOT_AVAILABLE or select evidence."))
        for eid in selected:
            item = idx.get(eid)
            if item is None:
                findings.append(_finding("CRITICAL", "UNKNOWN_EVIDENCE_ID",
                                         f"Selected id {eid} is not in the registry.",
                                         heading=hid, evidence_id=eid,
                                         action="Drop the id. Do not substitute another source."))
                continue
            esid = getattr(item, "study_id", "") or ""
            if study_id and esid and esid != study_id:
                findings.append(_finding("CRITICAL", "FOREIGN_STUDY",
                                         f"{eid} belongs to {esid}.",
                                         heading=hid, evidence_id=eid,
                                         action="Quarantine the foreign document."))
            if getattr(item, "content_type", "") in ("TABLE", "LISTING") and getattr(item, "table_data", None) is None:
                findings.append(_finding("MAJOR", "TABLE_STRUCTURE_MISSING",
                                         f"{eid} has no structured table.",
                                         heading=hid, evidence_id=eid,
                                         action="Keep the original grid before rendering."))
        _ownership(findings, hid, decision, idx, contracts)
    critical = [f for f in findings if f["severity"] == "CRITICAL"]
    return {"findings": findings, "critical": len(critical), "blocks_final": bool(critical),
            "status": "FAIL" if critical else ("REVIEW_REQUIRED" if findings else "PASS")}


def _ownership(findings, hid, decision, idx, contracts) -> None:
    contract = None
    for c in (contracts or {}).values():
        key = getattr(c, "legacy_heading_key", "") or getattr(c, "heading_number", "")
        if key == hid or getattr(c, "heading_id", "") == hid:
            contract = c
            break
    if contract is None:
        return
    domain = getattr(contract, "domain", "") or ""
    statuses = set(getattr(contract, "preferred_fact_statuses", []) or [])
    sources = set(getattr(contract, "expected_source_types", []) or [])
    selected = [_item(idx, eid) for eid in _ids(decision)]
    selected = [e for e in selected if e is not None]
    if "PLANNED" in statuses and "TLF" not in sources:
        if selected and all(getattr(e, "source_type", "") == "TLF" for e in selected):
            findings.append(_finding(
                "CRITICAL", "PLANNED_FACT_REPLACED",
                "A planned heading was populated only from observed TLF evidence.",
                heading=hid, action="Use Protocol evidence for the planned fact."))
    if hid == "9.7.1" or domain == "statistics":
        for e in selected:
            if getattr(e, "source_type", "") == "TLF" and getattr(e, "evidence_status", "") == "ACTUAL":
                findings.append(_finding(
                    "CRITICAL", "RESULT_IN_METHODS",
                    "An actual result was selected as statistical methodology.",
                    heading=hid, evidence_id=getattr(e, "evidence_id", ""),
                    action="Keep SAP or Protocol methodology. Place the result under the results heading."))


def _item(idx, eid):
    return idx.get(eid)


def _ids(decision: dict) -> list:
    if "selected_evidence_ids" in decision:
        return list(decision.get("selected_evidence_ids") or [])
    out = []
    for key in ("direct_protocol", "direct_sap", "direct_tlf", "related_evidence"):
        for row in decision.get(key) or []:
            if isinstance(row, dict) and row.get("evidence_id"):
                out.append(row["evidence_id"])
            elif isinstance(row, str):
                out.append(row)
    return out


def post_generation_checks(*, required_headings: list, rendered_sections: dict,
                           abbreviation_rows: list, selected_evidence: dict,
                           registry) -> dict:
    """`rendered_sections` maps heading key -> rendered text. `selected_evidence` maps heading -> ids."""
    findings = []
    idx = {getattr(e, "evidence_id", ""): e for e in getattr(registry, "items", []) or []}
    study_id = getattr(registry, "study_id", "") or ""
    for number, title in required_headings:
        text = rendered_sections.get(number)
        if text is None:
            findings.append(_finding("CRITICAL", "HEADING_MISSING",
                                     f"Required heading {number} {title} is absent.",
                                     heading=number, action="Restore the template heading."))
            continue
        if _PLACEHOLDER_RE.search(text or ""):
            findings.append(_finding("MAJOR", "PLACEHOLDER",
                                     "Rendered text still contains a placeholder.",
                                     heading=number, action="Replace with evidence or an explicit not-available statement."))
        ids = selected_evidence.get(number) or []
        if (text or "").strip() and not ids and "not available" not in (text or "").lower():
            findings.append(_finding("MAJOR", "PROVENANCE_MISSING",
                                     "Populated text has no evidence ids.",
                                     heading=number, action="Attach the population-map ids before marking final."))
        for eid in ids:
            item = idx.get(eid)
            if item is None:
                findings.append(_finding("CRITICAL", "UNKNOWN_EVIDENCE_ID", eid, heading=number,
                                         evidence_id=eid, action="Remove the unsupported id."))
            elif study_id and getattr(item, "study_id", "") and getattr(item, "study_id") != study_id:
                findings.append(_finding("CRITICAL", "FOREIGN_STUDY", eid, heading=number,
                                         evidence_id=eid, action="Remove foreign-study content."))
    for row in abbreviation_rows or []:
        abbr = row.get("Abbreviation") or ""
        expansion = row.get("Validated expansion") or ""
        evid = row.get("Supporting evidence IDs") or []
        if row.get("Definition status") == "DEFINED" and not expansion:
            findings.append(_finding("CRITICAL", "ABBREVIATION_UNSUPPORTED",
                                     f"{abbr} is marked defined without an expansion.",
                                     action="Remove the expansion or attach source evidence."))
        if expansion and not evid:
            findings.append(_finding("MAJOR", "ABBREVIATION_PROVENANCE",
                                     f"{abbr} expansion has no evidence id.",
                                     action="Attach the source evidence id."))
        if row.get("Definition status") == "CONFLICT":
            findings.append(_finding("MAJOR", "ABBREVIATION_CONFLICT",
                                     f"{abbr} is unresolved in the rendered list.",
                                     action="Human review."))
    critical = [f for f in findings if f["severity"] == "CRITICAL"]
    return {"findings": findings, "critical": len(critical), "blocks_final": bool(critical),
            "status": "FAIL" if critical else ("REVIEW_REQUIRED" if findings else "PASS")}
