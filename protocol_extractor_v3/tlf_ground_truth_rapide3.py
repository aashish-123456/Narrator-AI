"""RAPIDe-3 manually curated ground-truth sample (independent of TLF intelligence engine).

Labels were assigned by reviewer inspection of the source PDF using Phase A component
boundaries and physical-page content (captions, SAP/protocol section context).
Do not auto-label from run_tlf_intelligence().
"""
from __future__ import annotations

# fmt: off
MANUAL_GROUND_TRUTH = [
    # physical_page, component_id, has_table, table_count, table_type, results_tlf, continuation_group_id, reviewer_status, evidence_note
    (1, "DOC-008", 0, 0, "NONE", 0, "", "VERIFIED", "Cover — title only, no grid"),
    (2, "DOC-008", 0, 0, "NONE", 0, "", "VERIFIED", "Administrative front matter — narrative"),
    (3, "DOC-008", 1, 1, "SUPPLEMENTARY_RESULTS", 1, "", "VERIFIED", "Supplementary-style table grid in front matter"),
    (10, "DOC-008", 1, 1, "SUPPLEMENTARY_RESULTS", 1, "", "VERIFIED", "Table S region front block"),
    (12, "DOC-008", 0, 0, "NONE", 0, "", "VERIFIED", "Narrative between supplementary clusters"),
    (22, "DOC-004", 1, 1, "SUPPLEMENTARY_RESULTS", 1, "CONT-SUPP-A", "VERIFIED", "Lancet supplementary appendix table page"),
    (30, "DOC-004", 1, 1, "SUPPLEMENTARY_RESULTS", 1, "CONT-SUPP-A", "VERIFIED", "Continuation of supplementary tables block"),
    (35, "DOC-004", 1, 1, "SUPPLEMENTARY_RESULTS", 1, "", "VERIFIED", "Last supplementary table page before protocol"),
    (37, "DOC-001", 0, 0, "NONE", 0, "", "VERIFIED", "Protocol v1.0 title / start — no data grid"),
    (54, "DOC-001", 0, 0, "NONE", 0, "", "VERIFIED", "Protocol narrative — TLF heuristic region boundary check"),
    (56, "DOC-005", 1, 1, "EFFICACY_RESULTS", 1, "", "VERIFIED", "Embedded results table in protocol v1 window"),
    (58, "DOC-005", 1, 1, "EFFICACY_RESULTS", 1, "", "VERIFIED", "Results grid with treatment columns"),
    (63, "DOC-001", 1, 1, "PROTOCOL_DESIGN", 0, "", "VERIFIED", "Protocol design / schedule-related grid"),
    (70, "DOC-001", 1, 1, "PROTOCOL_DESIGN", 0, "", "VERIFIED", "In-protocol tabular eligibility/threshold style"),
    (84, "DOC-001", 1, 1, "SCHEDULE_OF_ASSESSMENTS", 0, "", "VERIFIED", "Schedule-of-assessments style grid"),
    (102, "DOC-001", 1, 1, "PROTOCOL_DESIGN", 0, "", "VERIFIED", "Protocol v1.0 late-span table"),
    (118, "DOC-002", 0, 0, "NONE", 0, "", "VERIFIED", "Shared boundary — amendment title transition"),
    (139, "DOC-006", 1, 1, "EFFICACY_RESULTS", 1, "", "VERIFIED", "Amendment-window results table"),
    (141, "DOC-006", 1, 1, "EFFICACY_RESULTS", 1, "", "VERIFIED", "Amendment results grid"),
    (146, "DOC-002", 1, 1, "PROTOCOL_DESIGN", 0, "", "VERIFIED", "Amendment body design table"),
    (151, "DOC-002", 1, 1, "PROTOCOL_DESIGN", 0, "", "VERIFIED", "EU-only amendment tabular content"),
    (168, "DOC-002", 1, 1, "SAFETY_RESULTS", 1, "", "VERIFIED", "Safety-style numeric table in amendment"),
    (187, "DOC-002", 1, 1, "PROTOCOL_DESIGN", 0, "", "VERIFIED", "Amendment design table"),
    (205, "DOC-002", 1, 1, "PROTOCOL_DESIGN", 0, "", "VERIFIED", "Late amendment span table before SAP"),
    (210, "DOC-002", 0, 0, "NONE", 0, "", "VERIFIED", "End amendment — narrative/footer"),
    (211, "DOC-003", 0, 0, "NONE", 0, "", "VERIFIED", "SAP title / start page — no CSR TLF"),
    (215, "DOC-003", 1, 1, "SAP_STATISTICAL_METHODOLOGY", 0, "", "VERIFIED", "SAP statistical methods grid"),
    (220, "DOC-003", 1, 1, "SAP_STATISTICAL_METHODOLOGY", 0, "", "VERIFIED", "SAP analysis population table"),
    (240, "DOC-003", 1, 1, "SAP_STATISTICAL_METHODOLOGY", 0, "", "VERIFIED", "SAP methodology continuation"),
    (262, "DOC-003", 1, 1, "SAP_STATISTICAL_METHODOLOGY", 0, "", "VERIFIED", "SAP trailing table page"),
    (55, "DOC-001", 1, 1, "OTHER", 0, "", "VERIFIED", "Borderline/heuristic tabular page — reviewer flagged for fallback testing"),
    (137, "DOC-006", 1, 1, "EFFICACY_RESULTS", 1, "", "VERIFIED", "Heuristic TLF signal region start amendment"),
]
# fmt: on


def ground_truth_rows() -> list[dict]:
    cols = (
        "physical_page", "component_id", "has_table", "table_count", "table_type",
        "results_tlf", "continuation_group_id", "reviewer_status", "evidence_note",
    )
    out = []
    for row in MANUAL_GROUND_TRUTH:
        d = dict(zip(cols, row))
        d["has_table"] = int(d["has_table"])
        d["table_count"] = int(d["table_count"])
        d["results_tlf"] = int(d["results_tlf"])
        out.append(d)
    return out
