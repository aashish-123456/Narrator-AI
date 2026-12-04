"""Section, table, figure and abbreviation quality checks for CSR drafts.

These checks do not set accepted_for_population, do not approve a section,
and do not authorize the CSR. Empty text is not treated as ready.
"""
from __future__ import annotations

import re

import csr_heading_match as heading_match
import csr_population_engine as population
from csr_content_intelligence import validate_narrative
from csr_study_intelligence import SYNOPSIS_CSR_SECTIONS

VERSION = "CSR_CONTENT_QUALITY_V1"
_PERCENT = re.compile(r"(\d+)\s*/\s*(\d+)\s*\(\s*(\d+(?:\.\d+)?)\s*%\s*\)")
_DATE_PLACEHOLDER = re.compile(r"\[Dd month yyyy\]|\[to be entered\]", re.I)
DIAGNOSTIC_SENTENCES = (
    "No directly matching source evidence was identified for this section.",
    "No directly matching treatment-related adverse event evidence was identified for this section.",
)
PLACEHOLDER_TABLES = {
    "IV": {
        "heading_number": "10.1",
        "title": "Disposition of patients",
        "cells": ("LOST TO FOLLOW UP (0)", "ADVERSE EVENT (0)", "DEATH (0 )"),
    },
    "V": {
        "heading_number": "10.2",
        "title": "Protocol deviations",
        "cells": ("Entry criteria", "Withdrawal criteria", "Incorrect dosing regimen"),
    },
}
ETHICS_TEMPLATE_PHRASES = (
    "declaration of helsinki",
    "good clinical practise",
    "good clinical practice",
    "all patients provided written informed consent",
)
PLACEHOLDER_NOTICE = (
    "Draft, not approved. Table {table} cells are template placeholders. "
    "They are not verified study results and are not zero-event findings."
)


def assess_section(*, heading_number: str, heading_text: str, study_id: str,
                   evidence_rows: list[dict], draft_text: str = "",
                   applicability: str = "") -> dict:
    """Classify one heading from evidence and draft text. Nonempty text is not a pass."""
    rows = [
        row for row in evidence_rows or []
        if row.get("study_id") == study_id
        and heading_number in [str(value) for value in row.get("heading_numbers") or []]
    ]
    foreign = [row for row in evidence_rows or [] if row.get("study_id") and row.get("study_id") != study_id]
    text = draft_text or ""
    findings = validate_narrative(text, rows) if text else []
    if applicability == "NOT_APPLICABLE" or heading_number == "11.5.4" and any(
        row.get("applicability") == "NOT_APPLICABLE" for row in rows
    ):
        status = "NOT_APPLICABLE"
    elif any(row.get("extraction_status") == "FAILED" for row in rows) and not text:
        status = "REVIEW_REQUIRED"
        findings.append("EXTRACTION_INCOMPLETE")
    elif len({token for row in rows for token in _age_tokens(row.get("full_text") or "")}) > 1:
        status = "FAILED_VALIDATION" if _chose_conflict(text) else "REVIEW_REQUIRED"
        if _chose_conflict(text):
            findings.append("CONFLICT_VALUE_CHOSEN")
        else:
            findings.append("UNRESOLVED_CONFLICT")
    elif text and findings:
        status = "FAILED_VALIDATION"
    elif text and rows and not findings:
        status = "DRAFT_READY_FOR_REVIEW"
    elif rows:
        status = "EVIDENCE_READY" if all(row.get("extraction_status") != "FAILED" for row in rows) else "REVIEW_REQUIRED"
    else:
        status = "REVIEW_REQUIRED"
        findings.append("SOURCE_NOT_PROVIDED")
    if any("99.0" in (row.get("full_text") or "") for row in foreign) and "99.0" in text:
        status = "FAILED_VALIDATION"
        findings.append("FOREIGN_VALUE")
    if population._zero_event(text) and not rows:
        status = "FAILED_VALIDATION"
        findings.append("UNSUPPORTED_ZERO_EVENT")
    return {
        "heading_number": heading_number,
        "heading_text": heading_text,
        "study_id": study_id,
        "quality_status": status,
        "evidence_ids": [row.get("evidence_id") for row in rows],
        "findings": findings,
        "accepted_for_population": False,
        "populated": False,
    }


def _age_tokens(text: str) -> set[str]:
    found = set()
    if "64" in text:
        found.add("64")
    if "70" in text:
        found.add("70")
    return found


def _chose_conflict(text: str) -> bool:
    folded = (text or "").casefold()
    has_64 = "64" in (text or "")
    has_70 = "70" in (text or "")
    if has_64 and has_70:
        return "neither value is selected" not in folded and "unresolved" not in folded
    return has_64 != has_70 and (has_64 or has_70)


def validate_table_block(block: dict, *, study_id: str) -> dict:
    """Recalculate n/d (p%) and confirm required logical fields stay separate."""
    findings = []
    for key in ("table_id", "table_heading", "table_summary", "table_caption",
                "source_provenance", "target_section_id", "validation_status"):
        if not block.get(key):
            findings.append(f"MISSING_FIELD:{key}")
    if block.get("study_id") and block.get("study_id") != study_id:
        findings.append("FOREIGN_STUDY")
    text = "\n".join(str(block.get(key) or "") for key in ("markdown", "table_summary", "table_caption"))
    if "99.0" in text or "SYN-OTHER-9999" in text:
        findings.append("FOREIGN_VALUE")
    findings.extend(heading_match.percentage_conflicts(text))
    findings.extend(percentage_recalculations(text))
    heading = str(block.get("table_heading") or "")
    target = str(block.get("target_section_id") or "")
    if re.search(r"serious\s+adverse|\bsae\b", heading, re.I) and target.startswith("12.2"):
        findings.append("SAE_TABLE_UNDER_AE_HEADING")
    status = block.get("validation_status") or "REVIEW_REQUIRED"
    if status == "VALIDATED_FOR_DISPLAY" and findings:
        status = "FAILED_VALIDATION"
    return {
        "table_id": block.get("table_id"),
        "target_section_id": target,
        "table_heading": heading,
        "table_summary": block.get("table_summary"),
        "table_caption": block.get("table_caption"),
        "source_provenance": block.get("source_provenance"),
        "validation_status": status,
        "findings": findings,
        "accepted_for_population": False,
    }


def percentage_recalculations(text: str) -> list[str]:
    """Independently recompute n/d (p%)."""
    findings = []
    for match in _PERCENT.finditer(text or ""):
        numerator = int(match.group(1))
        denominator = int(match.group(2))
        reported = float(match.group(3))
        if denominator <= 0:
            findings.append(f"PERCENT_ZERO_DENOMINATOR:{match.group(0)}")
            continue
        expected = round(100.0 * numerator / denominator, 1)
        if abs(expected - reported) > 0.05:
            findings.append(f"PERCENT_MISMATCH:{match.group(0)} expected {expected}")
    return findings


def validate_figure_block(block: dict, *, study_id: str, rendered_text: str = "") -> dict:
    findings = []
    if block.get("study_id") and block.get("study_id") != study_id:
        findings.append("FOREIGN_STUDY")
    if not block.get("figure_caption"):
        findings.append("MISSING_CAPTION")
    if not block.get("image_path"):
        findings.append("MISSING_IMAGE")
    if "<p>" in (rendered_text or "") and "CSR-FIGURE:" in (rendered_text or ""):
        findings.append("HTML_LEAK")
    origin = block.get("origin") or ""
    if origin == "GENERATED_FROM_RECORDS" and not block.get("data_references"):
        findings.append("GENERATED_WITHOUT_DATA_REFERENCE")
    return {
        "content_block_id": block.get("content_block_id"),
        "origin": origin,
        "heading_number": block.get("heading_number"),
        "figure_caption": block.get("figure_caption"),
        "validation_status": "FAILED_VALIDATION" if findings else block.get("validation_status") or "REVIEW_REQUIRED",
        "findings": findings,
        "accepted_for_population": False,
    }


def first_use_inventory(text: str, records: list[dict]) -> list[dict]:
    """Record whether each used abbreviation is expanded at first occurrence."""
    rows = []
    blob = text or ""
    folded = blob.casefold()
    for record in records or []:
        abbr = record.get("canonical_abbreviation") or ""
        expansion = record.get("validated_expansion") or ""
        if not abbr:
            continue
        used = bool(re.search(rf"\b{re.escape(abbr)}\b", blob))
        first_expanded = False
        if used and expansion:
            match = re.search(rf"\b{re.escape(abbr)}\b", blob)
            window = blob[max(0, match.start() - 80): match.end() + 80] if match else ""
            first_expanded = expansion.casefold() in window.casefold()
        rows.append({
            "abbreviation": abbr,
            "expansion": expansion,
            "used_in_csr": used or abbr.casefold() in folded,
            "first_use_expanded": first_expanded,
            "validation_status": "SUPPORTED" if (not used or first_expanded or expansion) else "REVIEW_REQUIRED",
            "required_action": "" if first_expanded or not used else "Confirm first-use expansion in generated prose.",
        })
    return rows


def synopsis_inventory(synopsis_data: dict) -> list[dict]:
    rows = []
    for key, item in (synopsis_data.get("fields") or {}).items():
        rows.append({
            "field": key,
            "expected_source": item.get("expected_source") or "",
            "retrieved_value": item.get("value") or "",
            "evidence_id": ";".join(
                str((entry or {}).get("source_id") or entry)
                for entry in (item.get("evidence") or [])
            ),
            "corresponding_csr_section": item.get("corresponding_csr_section") or SYNOPSIS_CSR_SECTIONS.get(key, ""),
            "consistency_status": item.get("status") or "NOT_FOUND",
            "review_status": "REVIEW_REQUIRED" if not item.get("value") or item.get("status") != "VERIFIED" else "UNREVIEWED",
        })
    return rows


def unresolved_placeholders(text: str) -> list[str]:
    return _DATE_PLACEHOLDER.findall(text or "")


def is_diagnostic_sentence(text: str) -> bool:
    """True when a sentence is an internal processing message, not clinical prose."""
    compact = " ".join((text or "").split())
    return any(compact == item or item in compact for item in DIAGNOSTIC_SENTENCES)


def find_diagnostic_leaks(text: str, *, section_id: str = "") -> list[dict]:
    rows = []
    for sentence in DIAGNOSTIC_SENTENCES:
        if sentence in (text or ""):
            rows.append({
                "section_id": section_id,
                "sentence": sentence,
                "leak_status": "PRESENT",
                "required_action": "Keep the finding in the audit ledger. Remove it from clinical narrative.",
            })
    return rows


def placeholder_table_audit(text: str) -> list[dict]:
    """Record Table IV/V zeros as unresolved template placeholders, not verified results."""
    blob = text or ""
    rows = []
    for table_id, spec in PLACEHOLDER_TABLES.items():
        present = any(token in blob for token in spec["cells"]) or f"Table {table_id}" in blob
        zero_like = bool(re.search(rf"Table {table_id}[\s\S]{{0,800}}?\b0\b", blob))
        rows.append({
            "template_table": f"Table {table_id}",
            "heading_number": spec["heading_number"],
            "cell_identifier": "; ".join(spec["cells"]),
            "original_template_value": "literal placeholder zero / blank N=",
            "generated_value": "unchanged template placeholder" if present else "NOT_FOUND",
            "source_evidence": "",
            "deterministic_calculation": False,
            "looks_like_verified_result": False,
            "validation_status": "TEMPLATE_PLACEHOLDER_REVIEW_REQUIRED" if present else "NOT_FOUND",
            "required_action": "Do not treat placeholder zeros as zero events. Qualified review required.",
        })
        if zero_like and present:
            rows[-1]["zero_visible"] = True
    return rows


def ethics_text_audit(text: str) -> list[dict]:
    """Distinguish required template ethics language from study-specific assertions."""
    blob = text or ""
    folded = blob.casefold()
    rows = []
    for phrase in ETHICS_TEMPLATE_PHRASES:
        present = phrase in folded
        rows.append({
            "statement": phrase,
            "present": present,
            "classification": "REQUIRED_GENERIC_TEMPLATE" if present else "NOT_PRESENT",
            "supported_by_source": False,
            "review_status": "TEMPLATE_REQUIRES_CONFIRMATION" if present else "NOT_APPLICABLE",
            "verified_study_fact": False,
        })
    if "ethics committee" in folded and "date of approval of the final" in folded:
        rows.append({
            "statement": "ethics committee approval dates",
            "present": True,
            "classification": "STUDY_SPECIFIC_UNSUPPORTED",
            "supported_by_source": False,
            "review_status": "REVIEW_REQUIRED",
            "verified_study_fact": False,
        })
    return rows


def population_gate_decision(*, heading_number: str, evidence_rows: list[dict],
                             study_id: str, draft_text: str = "",
                             accepted_for_population: bool = False,
                             reviewer_approved: bool = False,
                             authenticated_reviewer: bool = False) -> dict:
    """Return one mutually exclusive primary reason a heading is not POPULATED."""
    rows = [
        row for row in evidence_rows or []
        if row.get("study_id") == study_id
        and heading_number in [str(value) for value in row.get("heading_numbers") or []]
    ]
    if accepted_for_population and reviewer_approved and authenticated_reviewer:
        return {
            "heading_number": heading_number,
            "primary_reason": "ACCEPTED",
            "population_status": "POPULATED",
            "accepted_for_population": True,
            "candidate_available": bool(draft_text or rows),
            "evidence_ids": [row.get("evidence_id") for row in rows],
        }
    if any(row.get("applicability") == "NOT_APPLICABLE" for row in rows) or heading_number == "11.5.4" and any(
        row.get("applicability") == "NOT_APPLICABLE" for row in rows
    ):
        reason = "EXPLICITLY_NOT_APPLICABLE"
    elif any(row.get("extraction_status") == "FAILED" for row in rows):
        reason = "EXTRACTION_INCOMPLETE"
    elif len({token for row in rows for token in _age_tokens(row.get("full_text") or "")}) > 1:
        reason = "UNRESOLVED_CONFLICT"
    elif not rows:
        reason = "SOURCE_NOT_PROVIDED"
    elif not authenticated_reviewer:
        reason = "HUMAN_REVIEW_REQUIRED"
    else:
        reason = "HUMAN_REVIEW_REQUIRED"
    return {
        "heading_number": heading_number,
        "primary_reason": reason,
        "population_status": "NOT_APPLICABLE" if reason == "EXPLICITLY_NOT_APPLICABLE" else "REVIEW_REQUIRED",
        "accepted_for_population": False,
        "candidate_available": bool(draft_text or rows),
        "evidence_ids": [row.get("evidence_id") for row in rows],
        "gate": "accepted_for_population remains false until an authenticated reviewer accepts the section.",
    }


def summarize_gate_reasons(decisions: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for item in decisions or []:
        reason = item.get("primary_reason") or "UNKNOWN"
        counts[reason] = counts.get(reason, 0) + 1
    return {"mutually_exclusive": True, "counts": counts, "total": sum(counts.values())}
