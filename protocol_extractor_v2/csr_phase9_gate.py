"""Phase 9 evidence eligibility gate. Deterministic, local, and isolated from production.

This module does not extract PDFs, call a model, open a network connection, or write the
production registry, population map, or DOCX. It reads stored evidence and the existing
expected-contract-1 heading contracts.
"""
from __future__ import annotations

import json
from pathlib import Path

import csr_post_extraction as post

GATE_VERSION = "CSR_PHASE9_GATE_V1"
CONTRACT_VERSION = "expected-contract-1"

ELIGIBLE = "ELIGIBLE_FOR_PILOT_POPULATION"
BLOCKED_MISSING = "BLOCKED_MISSING_EVIDENCE"
BLOCKED_WRONG = "BLOCKED_WRONG_STUDY"
REVIEW = "REVIEW_REQUIRED"
CONTRACT_REVIEW = "CONTRACT_REVIEW_REQUIRED"
STATUSES = {ELIGIBLE, BLOCKED_MISSING, BLOCKED_WRONG, REVIEW, CONTRACT_REVIEW}

CONFIRMED_MATCH = "CONFIRMED_MATCH"
CONFIRMED_MISMATCH = "CONFIRMED_MISMATCH"
UNASSESSED = "UNASSESSED"
ABSTAIN = "ABSTAIN"
PRESERVATION_PASSED = "PASSED"
PRESERVATION_FAILED = "FAILED"
PRESERVATION_UNVERIFIED = "UNVERIFIED"


def reviewed_contract(number: str, title: str, parent_number: str = "", parent_stable: str = "") -> dict:
    """Extend expected-contract-1. Do not invent a requirement the template engine did not state."""
    import csr_template_intelligence as templates
    base = templates.contract_for_heading(number, title, parent_number, parent_stable).to_dict()
    statuses = set(base.get("preferred_fact_statuses") or [])
    sources = list(base.get("expected_source_types") or [])
    table_policy = base.get("table_policy") or "OPTIONAL"
    figure_policy = base.get("figure_policy") or "OPTIONAL"
    purpose = base.get("heading_purpose") or ""
    observed = []
    if "ACTUAL" in statuses and "TLF" in sources:
        if table_policy == "REQUIRED":
            observed.append("TLF_TABLE")
        if figure_policy == "REQUIRED":
            observed.append("TLF_FIGURE")
    planned = []
    if "PROTOCOL" in sources:
        planned.append("PROTOCOL")
    if "SAP" in sources:
        planned.append("SAP")
    if not purpose or not sources and not base.get("domain"):
        contract_state = CONTRACT_REVIEW
    else:
        contract_state = "ESTABLISHED"
    required_metadata = ["evidence_id", "source_role", "page_number"]
    return {
        "heading_id": base.get("heading_id"),
        "heading_number": base.get("heading_number") or str(number),
        "heading_title": base.get("heading_title") or title,
        "parent_heading_id": base.get("parent_heading_id") or "",
        "section_purpose": purpose,
        "required_source_roles": sources,
        "required_evidence_types": list(base.get("expected_content_types") or []),
        "planned_evidence_requirements": planned,
        "observed_evidence_requirements": observed,
        "table_figure_policy": {"table": table_policy, "figure": figure_policy},
        "study_identity_policy": "REQUIRED_FOR_OBSERVED_TLF" if observed else "PACKAGE_MEMBERSHIP_ONLY",
        "required_metadata": required_metadata,
        "validation_rules": list(base.get("validation_rules") or []),
        "missing_evidence_policy": base.get("missing_evidence_behavior") or "NOT_AVAILABLE",
        "conflict_policy": "RETAIN_AND_REVIEW",
        "population_eligibility_requirements": [
            "contract state ESTABLISHED",
            "required planned passages present",
            "required observed TLF artifacts present",
            "observed artifacts have CONFIRMED_MATCH identity",
            "no unresolved conflict",
        ],
        "human_review_requirements": _human_review_requirements(base),
        "contract_state": contract_state,
        "contract_version": base.get("contract_version") or CONTRACT_VERSION,
        "domain": base.get("domain") or "",
        "preferred_fact_statuses": list(base.get("preferred_fact_statuses") or []),
        "accept_pattern": (base.get("required_content_concepts") or [""])[0] if base.get("required_content_concepts") else "",
        "reject_pattern": (base.get("excluded_content_concepts") or [""])[0] if base.get("excluded_content_concepts") else "",
        "retrieval_concepts": post._concepts(title),
        "expected_narrative_depth": "subsection",
        "prohibited_inferences": [
            "Do not treat a missing result table as a zero-event finding.",
            "Do not treat UNASSESSED identity as a match.",
            "Do not treat a title match as study verification.",
        ],
        "base_contract": {
            "table_policy": table_policy,
            "figure_policy": figure_policy,
            "human_review_required": bool(base.get("human_review_required")),
        },
    }


def verify_identity(item: dict, expected_study: str = "") -> dict:
    """Classify identity from stored fields. A title match is never promoted to a match."""
    status = (item.get("identity_status") or "").strip()
    upper = status.upper()
    row_study = (item.get("study_id") or "").strip()
    unresolved = []
    if not status:
        unresolved.append("identity_status")
    if not item.get("title"):
        unresolved.append("title")
    if not item.get("document_id"):
        unresolved.append("document_id")
    if upper in {"FOREIGN", "MISMATCH"} or "FOREIGN" in upper or "MISMATCH" in upper:
        result = CONFIRMED_MISMATCH
        explanation = "The stored identity status says this artifact is not the target study."
    elif row_study and expected_study and row_study != expected_study:
        result = CONFIRMED_MISMATCH
        explanation = "The stored study id differs from the requested study package."
    elif upper in {"", "UNASSESSED", "UNKNOWN", "NO_IDENTITY_SIGNAL"} or "ABSENT" in upper or "UNASSESSED" in upper:
        result = UNASSESSED
        explanation = "Identity is unresolved. UNASSESSED is not a match, including when the package study id is present."
    elif any(token in upper for token in ("ACCEPTED", "SAME_STUDY", "CONFIRMED", "VERIFIED")) and (
        not expected_study or not row_study or row_study == expected_study
    ):
        result = CONFIRMED_MATCH
        explanation = "The stored identity status is an explicit positive verification and the study id does not disagree."
    else:
        result = ABSTAIN
        explanation = "The stored fields do not support a match or a mismatch."
    return {
        "evidence_id": item.get("evidence_id") or "",
        "result": result,
        "identity_status": status,
        "study_id": row_study,
        "expected_study_id": expected_study,
        "document_id": item.get("document_id") or "",
        "page_number": item.get("page_number"),
        "title": item.get("title") or "",
        "content_type": item.get("content_type") or "",
        "source_role": item.get("source_role") or "",
        "fields_used": ["identity_status", "study_id", "document_id", "page_number", "title", "content_type"],
        "unresolved_fields": unresolved,
        "title_used_as_proof": False,
        "explanation": explanation,
    }


def eligibility_decision(contract: dict, packet: dict, *, identity_by_id: dict | None = None,
                         conflicts: list | None = None, malformed: list | None = None,
                         wrong_study_ids: list | None = None) -> dict:
    """Decide eligibility before any population step. REVIEW_REQUIRED is never eligible."""
    identity_by_id = identity_by_id or {}
    conflicts = list(conflicts or [])
    malformed = list(malformed or [])
    wrong_study_ids = list(wrong_study_ids or [])
    reasons = []
    rules = []
    tables = list(packet.get("tables") or [])
    protocol = list(packet.get("protocol") or [])
    sap = list(packet.get("sap") or [])
    observed = list(contract.get("observed_evidence_requirements") or [])
    planned = list(contract.get("planned_evidence_requirements") or [])

    def add(code: str, passed: bool, detail: str) -> None:
        rules.append({"rule": code, "passed": passed, "detail": detail})
        if not passed:
            reasons.append(code)

    if contract.get("contract_state") == CONTRACT_REVIEW:
        add("CONTRACT_REQUIREMENT_UNRESOLVED", False, "The heading requirement is not established.")
        return _decision(contract, packet, CONTRACT_REVIEW, reasons, rules, conflicts, identity_by_id)

    table_ids = {item.get("evidence_id") for item in tables if item.get("content_type") == "TABLE" or item.get("grid") is not None}
    figure_ids = {item.get("evidence_id") for item in tables if item.get("content_type") == "FIGURE"}
    selected_identity = [identity_by_id.get(item.get("evidence_id")) or verify_identity(item, "") for item in tables]
    mismatched = [row for row in selected_identity if row and row.get("result") == CONFIRMED_MISMATCH]
    unassessed = [row for row in selected_identity if row and row.get("result") in {UNASSESSED, ABSTAIN}]
    confirmed = [row for row in selected_identity if row and row.get("result") == CONFIRMED_MATCH]

    if wrong_study_ids or mismatched:
        add("TABLE_STUDY_ID_MISMATCH", False, "A candidate artifact belongs to a different study.")
        status_bias = BLOCKED_WRONG
    else:
        add("TABLE_STUDY_ID_MISMATCH", True, "No confirmed wrong-study artifact was selected.")
        status_bias = ""

    if "TLF_TABLE" in observed and not any(item.get("content_type") == "TABLE" or item.get("grid") is not None for item in tables):
        add("OBSERVED_TLF_RESULT_MISSING", False, "No extracted observed table supports this heading.")
    elif "TLF_TABLE" in observed:
        add("OBSERVED_TLF_RESULT_MISSING", True, "An extracted table was selected.")
    if "TLF_FIGURE" in observed and not figure_ids:
        add("OBSERVED_TLF_FIGURE_MISSING", False, "No extracted figure supports this heading.")
    elif "TLF_FIGURE" in observed:
        add("OBSERVED_TLF_FIGURE_MISSING", True, "An extracted figure was selected.")

    if "PROTOCOL" in planned and not protocol:
        add("PLANNED_PROTOCOL_MISSING", False, "No Protocol passage was selected.")
    elif "PROTOCOL" in planned:
        add("PLANNED_PROTOCOL_MISSING", True, "A Protocol passage was selected.")
    if "SAP" in planned and not sap:
        add("PLANNED_SAP_MISSING", False, "No SAP passage was selected.")
    elif "SAP" in planned:
        add("PLANNED_SAP_MISSING", True, "A SAP passage was selected.")
    if not protocol and not sap and not tables and planned:
        add("NARRATIVE_PASSAGE_MISSING", False, "No planned passage was selected.")

    if unassessed:
        add("TABLE_STUDY_ID_UNASSESSED", False, "At least one selected artifact has unresolved identity.")
    elif tables and observed:
        add("TABLE_STUDY_ID_UNASSESSED", True, "Selected observed artifacts have explicit identity status.")

    if conflicts:
        add("DEFINITION_CONFLICT", False, "Protocol and SAP descriptions conflict.")
    if _duplicate_tables(tables):
        add("DUPLICATE_AMBIGUOUS_PROVENANCE", False, "More than one selected table shares a title and provenance.")
    if "footnote" in (contract.get("required_metadata") or []) and tables:
        missing_notes = [item.get("evidence_id") for item in tables if not item.get("footnotes")]
        if missing_notes:
            add("FOOTNOTE_MISSING", False, "A selected table has no footnote and the contract requires one.")
    if malformed:
        add("MALFORMED_EVIDENCE", False, "The evidence packet contains an empty or malformed record.")
    if contract.get("base_contract", {}).get("human_review_required") or contract.get("missing_evidence_policy") in {
        "REVIEW_REQUIRED", "CHILD_SECTION_STATUS"
    }:
        add("HUMAN_REVIEW_REQUIRED", False, "The heading contract requires human review before population.")
    if "MIXED" in (contract.get("preferred_fact_statuses") or []) and not confirmed:
        add("OBSERVED_COMPONENT_UNCONFIRMED", False, "Mixed planned and observed content has no confirmed observed artifact.")

    status = _status_from(reasons, status_bias)
    return _decision(contract, packet, status, reasons, rules, conflicts, identity_by_id)


def preservation_check(source: dict, block: dict | None) -> dict:
    """Compare the stored table object with the candidate block. Do not repair either side."""
    structured = source.get("structured_content") if isinstance(source.get("structured_content"), dict) else {}
    footnotes = list(source.get("footnotes") or structured.get("footnotes") or [])
    abbreviations = structured.get("abbreviations")
    grid = source.get("grid")
    if grid is None:
        grid = structured.get("grid") or structured.get("table_grid") or structured.get("rows")
    original_table = structured.get("table")
    canonical = {
        "evidence_id": source.get("evidence_id") or "",
        "title": source.get("title") or "",
        "grid": grid,
        "original_table": original_table,
        "caption": source.get("caption") or "",
        "footnotes": footnotes,
        "abbreviations": abbreviations,
        "page_number": source.get("page_number"),
        "document_id": source.get("document_id") or "",
    }
    if block is None:
        result, reason = PRESERVATION_UNVERIFIED, "NO_CANDIDATE_BLOCK"
    elif original_table is not None and block.get("grid") is None and block.get("original_table") is None:
        result, reason = PRESERVATION_FAILED, "CANDIDATE_OMITTED_SOURCE_TABLE"
    elif grid is None and original_table is None:
        result, reason = PRESERVATION_UNVERIFIED, "SOURCE_TABLE_REPRESENTATION_ABSENT"
    elif grid is not None and block.get("grid") != grid:
        result, reason = PRESERVATION_FAILED, "GRID_MISMATCH"
    elif (block.get("title") or "") != canonical["title"] or (block.get("caption") or "") != canonical["caption"]:
        result, reason = PRESERVATION_FAILED, "TITLE_OR_CAPTION_MISMATCH"
    elif list(block.get("footnotes") or []) != footnotes:
        result, reason = PRESERVATION_FAILED, "FOOTNOTE_MISMATCH"
    else:
        result, reason = PRESERVATION_PASSED, "SOURCE_AND_CANDIDATE_MATCH"
    return {
        "evidence_id": canonical["evidence_id"],
        "result": result,
        "reason": reason,
        "canonical": canonical,
        "candidate_title": None if block is None else block.get("title"),
        "candidate_grid": None if block is None else block.get("grid"),
        "candidate_caption": None if block is None else block.get("caption"),
        "candidate_footnotes": None if block is None else list(block.get("footnotes") or []),
        "eligible_implied": False,
    }


def attempt_production_promotion(decision: dict) -> dict:
    """Refuse production promotion. This phase has no writer for the registry, map, or DOCX."""
    return {
        "promoted": False,
        "reason_codes": ["PRODUCTION_PROMOTION_REFUSED"],
        "eligibility_status": decision.get("eligibility_status"),
        "production_population_map_updated": False,
        "production_registry_updated": False,
        "docx_written": False,
        "files_written": [],
    }


def evaluate_heading(number: str, title: str, evidence_rows: list, *, parent: str = "",
                     study_id: str = "", siblings: list[str] | None = None,
                     contract: dict | None = None) -> dict:
    clean, malformed = _split_records(evidence_rows)
    evidence = post.normalize_evidence(clean)
    reviewed = contract or reviewed_contract(number, title, parent)
    intent = post.heading_intent(reviewed, siblings)
    retrieved = post.retrieve(intent, evidence, study_id=study_id)
    packet = post.evidence_packet(reviewed, intent, retrieved)
    if reviewed.get("domain") == "artifact_registry":
        packet["tables"] = [
            item for item in evidence
            if item.get("source_role") == "TLF" and item.get("content_type") in {"TABLE", "FIGURE"}
        ]
    wrong = []
    identity_by_id = {}
    for item in evidence:
        if item.get("source_role") != "TLF" or item.get("content_type") not in {"TABLE", "FIGURE"}:
            continue
        if reviewed.get("domain") != "artifact_registry" and not _same_heading_match(intent, item):
            continue
        finding = verify_identity(item, study_id)
        identity_by_id[item.get("evidence_id")] = finding
        if finding["result"] == CONFIRMED_MISMATCH:
            wrong.append(finding["evidence_id"])
    conflicts = _definition_conflicts(packet.get("protocol") or [], packet.get("sap") or [])
    decision = eligibility_decision(
        reviewed, packet, identity_by_id=identity_by_id, conflicts=conflicts,
        malformed=malformed, wrong_study_ids=wrong,
    )
    draft = post.draft_section(packet, client=None)
    validation = post.validate_candidate(packet, draft)
    blocks = {block.get("evidence_id"): block for block in draft.get("table_blocks") or []}
    preservation = []
    for item in packet.get("tables") or []:
        source = _source_for(clean, item)
        preservation.append(preservation_check(source, blocks.get(item.get("evidence_id"))))
    zero = "MISSING_EVIDENCE_TREATED_AS_ZERO" in (validation.get("findings") or [])
    if zero:
        decision["reason_codes"] = list(dict.fromkeys(decision["reason_codes"] + ["ZERO_EVENT_INFERENCE_FORBIDDEN"]))
        if decision["eligibility_status"] == ELIGIBLE:
            decision["eligibility_status"] = REVIEW
    decision["model_invoked"] = False
    decision["production_eligible"] = False
    decision["promotion"] = attempt_production_promotion(decision)
    return {
        "contract": _public_contract(reviewed),
        "packet_status": packet.get("status"),
        "selected_evidence": _evidence_brief(packet),
        "decision": decision,
        "draft_text": draft.get("candidate_text") or "",
        "preservation": preservation,
        "identity": list(identity_by_id.values()),
        "model_invoked": False,
    }


def evaluate_package(evidence_rows: list, *, study_id: str = "") -> dict:
    import csr_content_contracts as contracts
    import csr_template_intelligence as templates
    built = templates.build_contracts(contracts.CSR_HEADINGS)
    by_number = {item.heading_number: item for item in built.values()}
    sections = []
    identity = []
    preservation = []
    seen_tables = set()
    for number, title, parent in ((row[0], row[1], row[2] if len(row) > 2 else "") for row in contracts.CSR_HEADINGS):
        base = by_number[str(number)]
        siblings = [other.heading_title for other in built.values() if other.heading_id != base.heading_id]
        outcome = evaluate_heading(
            number, title, evidence_rows, parent=parent, study_id=study_id, siblings=siblings,
            contract=reviewed_contract(number, title, parent, base.parent_heading_id),
        )
        decision = outcome["decision"]
        sections.append({
            "heading_id": decision["heading_id"],
            "heading_number": decision["heading_number"],
            "heading_title": decision["heading_title"],
            "contract_version": decision["contract_version"],
            "contract_state": decision["contract_state"],
            "eligibility_status": decision["eligibility_status"],
            "reason_codes": decision["reason_codes"],
            "explanation": decision["explanation"],
            "evidence_ids": [item["evidence_id"] for item in outcome["selected_evidence"]],
            "production_eligible": False,
            "model_invoked": False,
        })
        for finding in outcome["identity"]:
            if finding["evidence_id"] not in {row["evidence_id"] for row in identity}:
                identity.append(finding)
        for check in outcome["preservation"]:
            if check["evidence_id"] not in seen_tables:
                seen_tables.add(check["evidence_id"])
                preservation.append(check)
    return {"sections": sections, "identity": identity, "preservation": preservation,
            "contracts": [_public_contract(reviewed_contract(row[0], row[1], row[2] if len(row) > 2 else "", by_number[str(row[0])].parent_heading_id)) for row in contracts.CSR_HEADINGS]}


def write_phase9_artifacts(directory: Path, package_result: dict, *, test_report: dict, integrity: dict,
                           baseline: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    sections = package_result["sections"]
    counts = {status: sum(1 for row in sections if row["eligibility_status"] == status) for status in sorted(STATUSES)}
    identity_counts = {CONFIRMED_MATCH: 0, UNASSESSED: 0, CONFIRMED_MISMATCH: 0, ABSTAIN: 0}
    identity_counts.update(_count(package_result["identity"], "result"))
    preservation_counts = {PRESERVATION_PASSED: 0, PRESERVATION_FAILED: 0, PRESERVATION_UNVERIFIED: 0}
    preservation_counts.update(_count(package_result["preservation"], "result"))
    contract_review = sum(1 for row in sections if row["contract_state"] == CONTRACT_REVIEW)
    _dump(directory / "heading_contract_registry.json", {
        "contract_version": CONTRACT_VERSION,
        "gate_version": GATE_VERSION,
        "contracts": package_result["contracts"],
    })
    _dump(directory / "evidence_eligibility_ledger.json", {
        "gate_version": GATE_VERSION,
        "heading_count": len(sections),
        "production_population_permitted": False,
        "sections": sections,
    })
    _dump(directory / "study_identity_audit.json", {
        "gate_version": GATE_VERSION,
        "counts": identity_counts,
        "tables": package_result["identity"],
    })
    _dump(directory / "table_preservation_audit.json", {
        "gate_version": GATE_VERSION,
        "counts": preservation_counts,
        "checks": _preservation_public(package_result["preservation"]),
    })
    _dump(directory / "validation_test_report.json", test_report)
    blocked = counts.get(BLOCKED_MISSING, 0)
    lines = [
        "# Phase 9 evidence eligibility run",
        "",
        f"Headings processed: {len(sections)}.",
        "Status counts: " + ", ".join(f"{key} {value}" for key, value in counts.items()) + ".",
        f"Contracts requiring human review of the contract itself: {contract_review}.",
        "Study identity: " + ", ".join(f"{key} {value}" for key, value in identity_counts.items()) + ".",
        "Table preservation: " + ", ".join(f"{key} {value}" for key, value in preservation_counts.items()) + ".",
        f"Sections blocked for missing evidence: {blocked}.",
        f"Tests: {test_report.get('passed')} passed, {test_report.get('failed')} failed, {test_report.get('total')} total.",
        "Production integrity: " + integrity.get("result", "NOT_RUN") + ".",
        "No LLM, Jev SDK, or network call was made. Production population was not permitted.",
        "",
        "The prior pilot ledger remains the baseline. Phase 9 reclassifies headings from the stored contracts.",
        f"Prior pilot counts were ready {baseline.get('READY_FOR_DRAFT', 0)}, review {baseline.get('REVIEW_REQUIRED', 0)}, blocked {baseline.get('BLOCKED_MISSING_EVIDENCE', 0)}.",
        "Limitation: stored TLF grids live under structured_content.table, and the current candidate block keeps only a grid field. Those checks fail closed when the original table object is dropped.",
        "Limitation: every stored identity_status in this package is UNASSESSED. A matching package study id was not treated as verification.",
    ]
    (directory / "PHASE9_RUN_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _human_review_requirements(base: dict) -> list[str]:
    requirements = []
    if base.get("human_review_required"):
        requirements.append("CONTRACT_FLAGS_HUMAN_REVIEW")
    if base.get("missing_evidence_behavior") == "REVIEW_REQUIRED":
        requirements.append("MISSING_BEHAVIOR_REVIEW_REQUIRED")
    if base.get("missing_evidence_behavior") == "CHILD_SECTION_STATUS":
        requirements.append("CHILD_SECTION_STATUS")
    return requirements


def _definition_conflicts(protocol: list, sap: list) -> list:
    protocol_text = " ".join(item.get("text") or "" for item in protocol)
    sap_text = " ".join(item.get("text") or "" for item in sap)
    conflicts = []
    if _has(protocol_text, r"severe adverse event \(sae\)") and _has(sap_text, r"serious adverse event \(sae\)"):
        conflicts.append({
            "code": "SAE_SEVERE_VERSUS_SERIOUS",
            "detail": "Protocol uses severe adverse event (SAE) and SAP uses serious adverse event (SAE).",
        })
    if _has(sap_text, r"severe adverse event \(sae\)") and _has(protocol_text, r"serious adverse event \(sae\)"):
        conflicts.append({
            "code": "SAE_SEVERE_VERSUS_SERIOUS",
            "detail": "SAP uses severe adverse event (SAE) and Protocol uses serious adverse event (SAE).",
        })
    return conflicts


def _has(text: str, pattern: str) -> bool:
    import re
    return re.search(pattern, text or "", re.I) is not None


def _duplicate_tables(tables: list) -> bool:
    seen = {}
    for item in tables:
        if item.get("content_type") not in {"TABLE", ""} and item.get("grid") is None and item.get("content_type") != "TABLE":
            continue
        key = ((item.get("title") or "").casefold(), str(item.get("page_number")), item.get("document_id") or "")
        if not key[0]:
            continue
        seen.setdefault(key, []).append(item.get("evidence_id"))
    return any(len(ids) > 1 for ids in seen.values())


def _status_from(reasons: list[str], status_bias: str) -> str:
    if "CONTRACT_REQUIREMENT_UNRESOLVED" in reasons:
        return CONTRACT_REVIEW
    if status_bias == BLOCKED_WRONG or "TABLE_STUDY_ID_MISMATCH" in reasons:
        return BLOCKED_WRONG
    missing = {"OBSERVED_TLF_RESULT_MISSING", "OBSERVED_TLF_FIGURE_MISSING", "PLANNED_PROTOCOL_MISSING",
               "PLANNED_SAP_MISSING", "NARRATIVE_PASSAGE_MISSING"}
    observed_missing = {"OBSERVED_TLF_RESULT_MISSING", "OBSERVED_TLF_FIGURE_MISSING"}
    review = {"TABLE_STUDY_ID_UNASSESSED", "DEFINITION_CONFLICT", "DUPLICATE_AMBIGUOUS_PROVENANCE",
              "FOOTNOTE_MISSING", "MALFORMED_EVIDENCE", "HUMAN_REVIEW_REQUIRED", "OBSERVED_COMPONENT_UNCONFIRMED",
              "ZERO_EVENT_INFERENCE_FORBIDDEN"}
    if "TABLE_STUDY_ID_UNASSESSED" in reasons:
        return REVIEW
    if observed_missing & set(reasons):
        return BLOCKED_MISSING
    if review & set(reasons):
        return REVIEW
    if missing & set(reasons):
        return BLOCKED_MISSING
    if reasons:
        return REVIEW
    return ELIGIBLE


def _decision(contract, packet, status, reasons, rules, conflicts, identity_by_id) -> dict:
    explanation = _explain(status, reasons)
    evidence = _evidence_brief(packet)
    return {
        "heading_id": contract.get("heading_id"),
        "heading_number": contract.get("heading_number"),
        "heading_title": contract.get("heading_title"),
        "contract_version": contract.get("contract_version") or CONTRACT_VERSION,
        "contract_state": contract.get("contract_state"),
        "eligibility_status": status,
        "reason_codes": list(dict.fromkeys(reasons)),
        "explanation": explanation,
        "evidence": evidence,
        "conflicts": conflicts,
        "identity": [identity_by_id[item["evidence_id"]] for item in evidence if item["evidence_id"] in identity_by_id],
        "validation_rules": rules,
        "production_eligible": False,
        "pilot_population_permitted": status == ELIGIBLE,
    }


def _explain(status: str, reasons: list[str]) -> str:
    if status == ELIGIBLE:
        return "Required evidence is present and observed artifacts that are required have explicit matching identity."
    if status == BLOCKED_WRONG:
        return "A candidate table or figure is confirmed to belong to a different study and cannot be used."
    if status == BLOCKED_MISSING:
        return "Required planned or observed evidence is absent. Absence is not an observed zero."
    if status == CONTRACT_REVIEW:
        return "The heading contract is incomplete and needs review before an eligibility decision."
    return "The heading needs human review. Reason codes: " + ", ".join(reasons) + "."


def _evidence_brief(packet: dict) -> list[dict]:
    rows = []
    for role, key in (("PROTOCOL", "protocol"), ("SAP", "sap"), ("TLF", "tables")):
        for item in packet.get(key) or []:
            observed = role == "TLF"
            rows.append({
                "evidence_id": item.get("evidence_id") or "",
                "source_role": item.get("source_role") or role,
                "page_number": item.get("page_number"),
                "document_id": item.get("document_id") or "",
                "content_type": item.get("content_type") or "",
                "evidence_use": "OBSERVED" if observed else "PLANNED",
                "identity_status": item.get("identity_status") or "",
            })
    return rows


def _same_heading_match(intent: dict, item: dict) -> bool:
    haystack = " ".join([item.get("title") or "", item.get("text") or "", item.get("caption") or ""]).casefold()
    concepts = [concept.casefold() for concept in intent.get("retrieval_concepts") or []]
    accept = intent.get("accept_pattern") or ""
    if item.get("source_role") == "TLF":
        return post._strong_pattern_match(haystack, accept) or post._strong_concept(haystack, concepts)
    return post._concept_match(haystack, concepts, accept)


def _split_records(rows: list) -> tuple[list, list]:
    clean, malformed = [], []
    for row in rows or []:
        if not isinstance(row, dict):
            malformed.append({"reason": "NOT_AN_OBJECT"})
            continue
        if not (row.get("evidence_id") or row.get("full_text") or row.get("text") or row.get("title")):
            malformed.append({"reason": "EMPTY_RECORD"})
            continue
        clean.append(row)
    return clean, malformed


def _source_for(rows: list, item: dict) -> dict:
    for row in rows:
        if row.get("evidence_id") == item.get("evidence_id"):
            source = dict(row)
            source["grid"] = item.get("grid")
            source["footnotes"] = item.get("footnotes")
            return source
    return item


def _public_contract(contract: dict) -> dict:
    public = dict(contract)
    public.pop("base_contract", None)
    return public


def _count(rows: list, key: str) -> dict:
    counts = {}
    for row in rows:
        counts[row.get(key) or "ABSENT"] = counts.get(row.get(key) or "ABSENT", 0) + 1
    return counts


def _preservation_public(checks: list) -> list:
    public = []
    for check in checks:
        item = dict(check)
        canonical = dict(item.get("canonical") or {})
        item["canonical"] = {
            "evidence_id": canonical.get("evidence_id"),
            "title": canonical.get("title"),
            "caption": canonical.get("caption"),
            "footnotes": canonical.get("footnotes"),
            "abbreviations": canonical.get("abbreviations"),
            "page_number": canonical.get("page_number"),
            "document_id": canonical.get("document_id"),
            "grid_present": canonical.get("grid") is not None,
            "original_table_present": canonical.get("original_table") is not None,
        }
        item.pop("candidate_grid", None)
        public.append(item)
    return public


def _dump(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
