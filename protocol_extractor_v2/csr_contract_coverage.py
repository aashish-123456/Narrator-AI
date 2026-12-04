"""Coverage of the regulatory CSR template against expected-content contracts.

The inventory is the heading set the Word exporter actually writes into
Clinical_Study_Report_template_Version 2.0, plus the canonical ICH-E3 contract
headings. A heading is interpreted from its title and parent, not from its number.
Custom titles that only match the generic family stay unresolved.
"""
from __future__ import annotations

# Headings read from Clinical_Study_Report_template_Version 2.0.doc (Heading styles).
# Numbers are the exporter's display numbers. The contract id is still the title path.
EXPORTER_TEMPLATE_HEADINGS = [
    ("1", "Title Page", ""),
    ("2", "Synopsis", ""),
    ("3", "Table of Contents", ""),
    ("4", "List of Abbreviations and Definition of Terms", ""),
    ("5", "Ethics and Regulatory Approval", ""),
    ("5.1", "Independent Ethics Committee Approval", "5"),
    ("5.2", "Ethical Conduct of the Study", "5"),
    ("5.3", "Patient Information and Consent", "5"),
    ("5.4", "Regulatory Approval", "5"),
    ("6", "Investigators and Study Administrative Structure", ""),
    ("7", "Introduction", ""),
    ("7.1", "Therapeutic Area", "7"),
    ("7.2", "Rationale for the Study", "7"),
    ("8", "Study Objectives", ""),
    ("9", "Investigational Plan", ""),
    ("9.1", "Overall Study Design and Plan", "9"),
    ("9.1.1", "Study Timing", "9.1"),
    ("9.1.2", "Study Location", "9.1"),
    ("9.2", "Discussion of Study Design", "9"),
    ("9.3", "Selection of Study Population", "9"),
    ("9.3.1", "Inclusion Criteria", "9.3"),
    ("9.3.2", "Exclusion Criteria", "9.3"),
    ("9.3.3", "Withdrawal of Patients from Therapy or Assessment", "9.3"),
    ("9.4", "Treatments", "9"),
    ("9.4.1", "Treatments Administered", "9.4"),
    ("9.4.2", "Description of Investigational Products", "9.4"),
    ("9.4.3", "Method of Assigning Patients to Treatment Groups", "9.4"),
    ("9.4.4", "Selection of Doses in the Study", "9.4"),
    ("9.4.5", "Selection and Timing of Dose for Individual Patients", "9.4"),
    ("9.4.6", "Blinding", "9.4"),
    ("9.4.7", "Prior and Concomitant Therapy", "9.4"),
    ("9.4.8", "Treatment Compliance", "9.4"),
    ("9.5", "Efficacy and Safety Variables", "9"),
    ("9.5.1", "Efficacy and Safety Measurements Assessed", "9.5"),
    ("9.5.2", "Appropriateness of Measurements", "9.5"),
    ("9.5.3", "Efficacy Variables", "9.5"),
    ("9.6", "Data Quality Assurance", "9"),
    ("9.7", "Statistical Methods Planned in the Protocol and Determination of Sample Size", "9"),
    ("9.7.1", "Statistical and Analytical Plans", "9.7"),
    ("9.7.2", "Determination of Sample Size", "9.7"),
    ("9.8", "Changes in the Conduct of the Study or Planned Analyses", "9"),
    ("9.8.1", "Protocol Amendments", "9.8"),
    ("10", "Study Population", ""),
    ("10.1", "Disposition of Patients", "10"),
    ("10.2", "Protocol Deviations", "10"),
    ("11", "Efficacy Evaluations", ""),
    ("11.1", "Data Sets Analysed", "11"),
    ("11.2", "Demographic and Other Baseline Characteristics", "11"),
    ("11.3", "Measurements of Treatment Compliance", "11"),
    ("11.4", "Study Duration", "11"),
    ("11.5", "Efficacy Results and Tabulations of Patient Data", "11"),
    ("11.5.1", "Analysis of Efficacy", "11.5"),
    ("11.5.2", "Statistical and Analytical Issues", "11.5"),
    ("11.5.2.1", "Handling of Dropouts or Missing Data", "11.5.2"),
    ("11.5.3", "Tabulation of Individual Response Data", "11.5"),
    ("11.5.4", "Drug Dose and Relationship to Response", "11.5"),
    ("11.5.5", "By-Patient Displays", "11.5"),
    ("11.5.6", "Efficacy Conclusions", "11.5"),
    ("12", "Safety Evaluation", ""),
    ("12.1", "Extent of Exposure", "12"),
    ("12.2", "Adverse Events", "12"),
    ("12.2.1", "Brief Summary of Adverse Events", "12.2"),
    ("12.2.2", "Incidence of Adverse Events", "12.2"),
    ("12.2.3", "Treatment Related Adverse Events", "12.2"),
    ("12.2.4", "Listing of Adverse Events by Patients", "12.2"),
    ("12.3", "Serious Adverse Events and Other Significant Adverse Events", "12"),
    ("12.4", "Deaths", "12"),
    ("12.5", "Clinical Laboratory Evaluation", "12"),
    ("12.5.1", "Evaluation of Each Laboratory Parameter", "12.5"),
    ("12.6", "Vital Signs, Physical Findings and Other Observations Related to Safety", "12"),
    ("12.7", "Safety Conclusions", "12"),
    ("13", "Discussion and Overall Conclusions", ""),
    ("14", "Tables, Figures and Graphs", ""),
    ("15", "References", ""),
    ("16", "Appendices", ""),
]

_REQUIRED_FIELDS = (
    "heading_purpose", "expected_content_types", "expected_source_types",
    "preferred_fact_statuses", "table_policy", "figure_policy",
    "excluded_content_concepts", "missing_evidence_behavior",
    "cross_section_dependencies", "validation_rules",
)


def regulatory_headings() -> list:
    """Exporter inventory union the canonical contract list. First title for a number wins."""
    import csr_content_contracts as cc
    seen = {}
    for row in list(EXPORTER_TEMPLATE_HEADINGS) + list(cc.CSR_HEADINGS):
        seen.setdefault(str(row[0]), row)
    return list(seen.values())


def normalize_title(text: str) -> dict:
    """Conservative comparison form. Display text and stable IDs are never changed."""
    import re
    original = text or ""
    cleaned = original.casefold().replace("&", " and ").replace("/", " and ").replace("’", "'")
    cleaned = re.sub(r"\(\s*[a-z]{2,8}(?:['’]s)?\s*\)", " ", cleaned)
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    spaced = " ".join(cleaned.split())
    # Compact comparison repairs words accidentally fused by the Word template
    # (DRUGDOSE, OFADVERSE). It is exact, not fuzzy.
    compact = re.sub(r"[^a-z0-9]+", "", spaced)
    return {"original": original, "spaced": spaced, "compact": compact}


def match_title(observed: str, known: set) -> dict:
    import re
    left = normalize_title(observed)
    exact = [title for title in known if normalize_title(title)["spaced"] == left["spaced"]]
    if len(exact) == 1:
        raw = " ".join(re.sub(r"[^a-z0-9]+", " ", observed.casefold()).split())
        if raw != left["spaced"]:
            return {
                "status": "NORMALIZED_WHITESPACE",
                "matched_title": exact[0],
                "original": observed,
                "observed_normalized": raw,
                "contract_normalized": left["spaced"],
            }
        return {"status": "EXACT", "matched_title": exact[0], "original": observed}
    compact = [title for title in known if normalize_title(title)["compact"] == left["compact"]]
    if len(compact) == 1:
        return {
            "status": "NORMALIZED_WHITESPACE",
            "matched_title": compact[0],
            "original": observed,
            "observed_normalized": left["spaced"],
            "contract_normalized": normalize_title(compact[0])["spaced"],
        }
    if len(exact) > 1 or len(compact) > 1:
        return {"status": "AMBIGUOUS", "original": observed,
                "candidates": exact or compact}
    return {"status": "UNSUPPORTED", "original": observed}


def coverage_report(headings=None, observed_template_headings=None) -> dict:
    """Compare contracts with the regulatory inventory and any headings read from the template file."""
    from csr_template_intelligence import build_contracts
    rows = list(headings or regulatory_headings())
    contracts = build_contracts(rows)
    by_number = {}
    duplicate_numbers = []
    ambiguous = []
    unresolved = []
    incomplete = []
    wrong_types = []
    for contract in contracts.values():
        data = contract.to_dict()
        missing_fields = [name for name in _REQUIRED_FIELDS if name not in data]
        if missing_fields or not data.get("heading_purpose") or not data.get("expected_content_types"):
            incomplete.append({"heading_number": contract.heading_number, "missing": missing_fields or ["purpose_or_types"]})
        if "general csr content" in (contract.heading_purpose or "").lower():
            unresolved.append({
                "heading_number": contract.heading_number,
                "heading_title": contract.heading_title,
                "heading_id": contract.heading_id,
                "purpose": contract.heading_purpose,
            })
        elif contract.contract_confidence < 0.6:
            ambiguous.append({
                "heading_number": contract.heading_number,
                "heading_title": contract.heading_title,
                "reason": "matched a heading family but the domain tag is empty",
            })
        if contract.heading_number in by_number:
            duplicate_numbers.append(contract.heading_number)
        by_number[contract.heading_number] = contract.heading_id
        if contract.heading_number == "9.7.1" and "TLF" in (contract.expected_source_types or []):
            wrong_types.append({"heading_number": "9.7.1", "issue": "statistical methods contract allows TLF results"})
        if contract.domain == "objectives" and "TLF" in (contract.expected_source_types or []):
            wrong_types.append({"heading_number": contract.heading_number, "issue": "objectives contract allows TLF"})
        purpose = (contract.heading_purpose or "").lower()
        if contract.heading_number in {"11.5.4", "12.2.3"} and "planned treatment" in purpose:
            wrong_types.append({
                "heading_number": contract.heading_number,
                "issue": "result heading inherited the planned-treatment contract",
            })
    observed = [str(h).strip() for h in (observed_template_headings or []) if str(h).strip()]
    unsupported = []
    normalization_decisions = []
    ambiguous_matches = []
    if observed:
        known = {c.heading_title for c in contracts.values()}
        for title in observed:
            match = match_title(title, known)
            if match["status"] == "NORMALIZED_WHITESPACE":
                normalization_decisions.append(match)
            elif match["status"] == "AMBIGUOUS":
                ambiguous_matches.append(match)
            elif match["status"] == "UNSUPPORTED":
                unsupported.append(title)
    return {
        "template_nodes": len(rows),
        "contracts": len(contracts),
        "contract_review": [
            {
                "heading_number": c.heading_number,
                "heading_title": c.heading_title,
                "heading_id": c.heading_id,
                "parent_heading_id": c.parent_heading_id,
                "purpose": c.heading_purpose,
                "expected_sources": list(c.expected_source_types or []),
                "expected_content_types": list(c.expected_content_types or []),
                "artifact_policy": {
                    "table": c.table_policy,
                    "figure": c.figure_policy,
                },
                "missing_evidence_behavior": c.missing_evidence_behavior,
                "confidence": c.contract_confidence,
                "unresolved_issues": (
                    ["generic purpose"]
                    if "general csr content" in (c.heading_purpose or "").lower()
                    else (["low-confidence semantic assignment"] if c.contract_confidence < 0.6 else [])
                ),
            }
            for c in contracts.values()
        ],
        "missing_contracts": [r[0] for r in rows if r[0] not in by_number],
        "duplicate_or_ambiguous": duplicate_numbers,
        "low_confidence": ambiguous,
        "unresolved_interpretation": unresolved,
        "incomplete_contracts": incomplete,
        "incorrect_content_types": wrong_types,
        "unsupported_template_nodes": unsupported,
        "normalization_decisions": normalization_decisions,
        "ambiguous_heading_matches": ambiguous_matches,
        "contract_ids": {c.heading_number: c.heading_id for c in contracts.values()},
    }
