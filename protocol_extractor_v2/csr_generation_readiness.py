"""Engine 11 – CSR generation readiness gates (composite + existing package gate)."""
from __future__ import annotations

READINESS_KEYS = (
    "PACKAGE_IDENTITY_READY",
    "DOCUMENT_CLASSIFICATION_READY",
    "PROTOCOL_VERSION_READY",
    "SAP_LINKAGE_READY",
    "EXTRACTION_READY",
    "EVIDENCE_READY",
    "RESULTS_SOURCE_READY",
    "TABLE_FIGURE_READY",
    "CSR_ASSEMBLY_READY",
    "CLINICAL_REVIEW_READY",
    "COMPOSITE_ANALYSIS_READY",
)


def assess_from_composite(composite: dict | None, *, package_valid: bool = False) -> dict:
    """Explicit blockers — never collapse to a single percentage."""
    comp = composite or {}
    boundaries = (comp.get("boundaries") or {})
    components = boundaries.get("components") or []
    classifications = comp.get("classifications") or []
    blockers = list(comp.get("blockers") or [])

    status = {k: {"ready": False, "blockers": []} for k in READINESS_KEYS}

    if comp.get("phase") == "A" and comp.get("source_hash"):
        status["COMPOSITE_ANALYSIS_READY"]["ready"] = len(components) >= 2
        if not status["COMPOSITE_ANALYSIS_READY"]["ready"]:
            status["COMPOSITE_ANALYSIS_READY"]["blockers"].append(
                "Run composite analysis on a multi-component PDF or verify boundaries.")
    else:
        status["COMPOSITE_ANALYSIS_READY"]["blockers"].append("Composite Phase A analysis not cached.")

    has_proto = any(c.get("document_type") in ("CLINICAL_PROTOCOL", "PROTOCOL_AMENDMENT")
                    for c in classifications)
    has_sap = any(c.get("document_type") == "STATISTICAL_ANALYSIS_PLAN" for c in classifications)
    has_results = any(c.get("document_type") in ("TLF_PACKAGE", "SUPPLEMENTARY_APPENDIX")
                      for c in classifications)

    status["DOCUMENT_CLASSIFICATION_READY"]["ready"] = len(classifications) >= 2 and has_proto
    status["PROTOCOL_VERSION_READY"]["ready"] = sum(
        1 for c in classifications if c.get("document_type") in ("CLINICAL_PROTOCOL", "PROTOCOL_AMENDMENT")
    ) >= 2
    status["SAP_LINKAGE_READY"]["ready"] = has_sap
    status["RESULTS_SOURCE_READY"]["ready"] = has_results
    status["EVIDENCE_READY"]["ready"] = False
    status["EVIDENCE_READY"]["blockers"].append("Phase C evidence registry not run.")
    status["CSR_ASSEMBLY_READY"]["ready"] = False
    status["CSR_ASSEMBLY_READY"]["blockers"].append(
        "Full evidence-driven assembly not enabled until Phases C–D pass.")
    status["CLINICAL_REVIEW_READY"]["ready"] = False
    status["PACKAGE_IDENTITY_READY"]["ready"] = package_valid

    allow_csr_build = package_valid and status["COMPOSITE_ANALYSIS_READY"]["ready"]
    return {
        "status": status,
        "allow_csr_build": allow_csr_build,
        "advisory_blockers": blockers,
        "summary": "Partial drafting may be possible; complete final-results CSR requires RESULTS_SOURCE_READY.",
    }
