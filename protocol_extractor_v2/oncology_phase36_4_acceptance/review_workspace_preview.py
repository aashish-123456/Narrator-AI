"""Local preview of the coverage workspace. It does not authenticate a reviewer."""
import streamlit as st

import csr_evidence_coverage as coverage

st.set_page_config(page_title="Phase 36.4 coverage preview", layout="wide")
st.title("Evidence coverage workspace")
coverage.render_workspace({
    "summary": {"counts": {"INSUFFICIENT_OR_CONTRADICTORY": 2, "AWAITING_REVIEWER": 1, "EXTRACTION_FAILED": 1}},
    "gaps": [{
        "study": "SYN-P36-ONC-3001",
        "section": "9.7.2",
        "missing_evidence_category": "PROTOCOL, SAP",
        "status": "INSUFFICIENT_OR_CONTRADICTORY",
        "suggested_next_action": "Keep the conflict unresolved until authorized reconciliation.",
    }],
    "rows": [
        {"study_id": "SYN-P36-CARD-1001", "heading_number": "11.2", "coverage_stage": "INSUFFICIENT_OR_CONTRADICTORY", "evidence_ids": ["EV-P34-BASE", "EV-P34-BASE2"], "next_action": "Keep the conflict unresolved."},
        {"study_id": "SYN-P36-ONC-3001", "heading_number": "9.7.2", "coverage_stage": "INSUFFICIENT_OR_CONTRADICTORY", "evidence_ids": [], "next_action": "Keep planned sample size unresolved."},
        {"study_id": "SYN-P36-CARD-1001", "heading_number": "9.6", "coverage_stage": "EXTRACTION_FAILED", "evidence_ids": ["EV-P35-DQ"], "next_action": "Repair extraction. Do not treat empty text as zero events."},
    ],
})
