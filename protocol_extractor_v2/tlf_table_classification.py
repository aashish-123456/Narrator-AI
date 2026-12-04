"""Semantic table classification (separate from structural detection)."""
from __future__ import annotations

import re

from tlf_intelligence_schemas import RESULTS_TLF_CATEGORIES, TableCategory
from tlf_table_detection import TableCandidate


def classify_table(
    cand: TableCandidate,
    *,
    component_type: str = "",
    regional: str = "",
) -> tuple[str, float, list[str], str]:
    """Returns (category, semantic_confidence, rationale_lines, results_tlf_class)."""
    blob = f"{cand.table_number} {cand.caption} {cand.section_heading} {cand.page_text[:5000]}".lower()
    comp = (component_type or "").upper()
    rationale: list[str] = []

    if comp == "STATISTICAL_ANALYSIS_PLAN":
        rationale.append("Component type is SAP")
        return (
            TableCategory.SAP_STATISTICAL_METHODOLOGY.value,
            0.75,
            rationale,
            "NOT_RESULTS",
        )

    if re.search(r"schedule of (activities|assessments)|\bsoa\b", blob):
        rationale.append("Caption/section matches schedule of activities")
        return TableCategory.SCHEDULE_OF_ASSESSMENTS.value, 0.8, rationale, "NOT_RESULTS"

    if re.search(r"inclusion criterion|exclusion criterion|eligibility", blob):
        rationale.append("Eligibility language")
        return TableCategory.ELIGIBILITY_CRITERIA.value, 0.75, rationale, "NOT_RESULTS"

    if re.search(r"supplementary\s+table\s+s|\btable\s+s\d", blob):
        rationale.append("Supplementary table identifier")
        cat = TableCategory.SUPPLEMENTARY_RESULTS.value
        return cat, 0.7, rationale, "CANDIDATE"

    if re.search(r"adverse event|\bsae\b|serious adverse|teae", blob):
        rationale.append("Safety terminology")
        return TableCategory.SAFETY_RESULTS.value, 0.72, rationale, "CANDIDATE"

    if re.search(r"efficacy|primary endpoint|secondary endpoint|odds ratio|hazard ratio", blob):
        rationale.append("Efficacy/endpoint terminology")
        return TableCategory.EFFICACY_RESULTS.value, 0.72, rationale, "CANDIDATE"

    if re.search(r"disposition|withdrawn|completed|randomiz", blob):
        rationale.append("Disposition language")
        return TableCategory.PARTICIPANT_DISPOSITION.value, 0.68, rationale, "CANDIDATE"

    if re.search(r"demographic|baseline characteristic", blob):
        rationale.append("Baseline/demographics")
        return TableCategory.DEMOGRAPHICS_BASELINE.value, 0.68, rationale, "CANDIDATE"

    if re.search(r"pharmacokinetic|\bpk\b|auc|cmax", blob):
        rationale.append("PK terminology")
        return TableCategory.PHARMACOKINETIC_RESULTS.value, 0.65, rationale, "CANDIDATE"

    if re.search(r"safety monitoring|stopping rule|dsmb", blob):
        rationale.append("Safety monitoring guidance")
        return TableCategory.SAFETY_MONITORING_GUIDANCE.value, 0.65, rationale, "NOT_RESULTS"

    if comp in ("CLINICAL_PROTOCOL", "PROTOCOL_AMENDMENT"):
        if re.search(r"\btable\s+\d", blob) and not cand.signals.clinical_terminology:
            rationale.append("Protocol component; design table without results signals")
            return TableCategory.PROTOCOL_DESIGN.value, 0.55, rationale, "NOT_RESULTS"

    if cand.signals.clinical_terminology:
        rationale.append("Clinical terminology present but category ambiguous")
        return TableCategory.UNRESOLVED.value, 0.4, rationale, "UNRESOLVED"

    if comp == "SUPPLEMENTARY_APPENDIX":
        rationale.append("Supplementary appendix component")
        return TableCategory.SUPPLEMENTARY_RESULTS.value, 0.5, rationale, "CANDIDATE"

    rationale.append("Insufficient semantic signals")
    return TableCategory.OTHER.value, 0.35, rationale, "NOT_RESULTS"


def is_results_tlf_category(category: str) -> bool:
    try:
        return TableCategory(category) in RESULTS_TLF_CATEGORIES
    except ValueError:
        return False
