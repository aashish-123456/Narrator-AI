"""Engine 3 – Clinical document classification (deterministic first pass)."""
from __future__ import annotations

from composite_schemas import DocumentComponent


class ClinicalDocumentClassificationAgent:
    """Refine component types using boundary evidence; no LLM required for Phase A."""

    def run(self, components: list[DocumentComponent]) -> list[dict]:
        out = []
        for c in components:
            dtype = c.document_type or "UNKNOWN_DOCUMENT"
            subtype = c.document_subtype or ""
            conf = 0.75
            evidence = list(c.boundary_evidence or [])
            questions = list(c.unresolved_questions or [])

            if dtype == "PROTOCOL_AMENDMENT" and not c.regional_applicability:
                questions.append("Confirm regional applicability (EU-only vs global).")
            if dtype == "STATISTICAL_ANALYSIS_PLAN" and not c.supporting_evidence:
                questions.append("Confirm which protocol amendment the SAP is based on.")
            if dtype == "SUPPLEMENTARY_APPENDIX":
                subtype = "PUBLISHED_SUPPLEMENT"
                conf = 0.8
            if dtype == "REFERENCE_DOCUMENT":
                conf = 0.55
                questions.append("Confirm whether front matter is publication supplement vs admin pages.")

            out.append({
                "component_id": c.component_id,
                "document_type": dtype,
                "document_subtype": subtype,
                "classification_confidence": conf,
                "supporting_evidence": evidence + list(c.supporting_evidence or []),
                "unresolved_questions": questions,
                "validation_status": "PENDING",
                "physical_pages": (c.physical_page_start, c.physical_page_end),
                "protocol_number": c.protocol_number,
                "version": c.version,
                "document_date": c.document_date,
                "regional_applicability": c.regional_applicability,
            })
        return out
