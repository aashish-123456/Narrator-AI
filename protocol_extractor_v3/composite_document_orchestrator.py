"""Orchestrates composite clinical document intelligence (Phase A–E)."""
from __future__ import annotations

import json
from pathlib import Path

from composite_document_inventory import CompositeDocumentInventoryAgent
from document_boundary_detector import DocumentBoundaryDetectionAgent
from clinical_document_classifier import ClinicalDocumentClassificationAgent
from composite_schemas import CompositeAnalysisResult


def run_phase_a(
    pdf_bytes: bytes,
    *,
    source_document_id: str = "SRC-001",
    source_filename: str = "",
) -> CompositeAnalysisResult:
    """Inventory + boundaries + classification. Does not extract evidence or generate CSR."""
    inv_agent = CompositeDocumentInventoryAgent()
    pages, shash = inv_agent.run(pdf_bytes, source_document_id=source_document_id)

    b_agent = DocumentBoundaryDetectionAgent()
    boundaries = b_agent.run(
        pdf_bytes, source_document_id=source_document_id, source_hash=shash, inventory=pages,
    )

    c_agent = ClinicalDocumentClassificationAgent()
    classifications = c_agent.run(boundaries.components)

    blockers = []
    if len(boundaries.components) < 2:
        blockers.append("COMPOSITE: fewer than 2 logical components detected — verify boundary rules.")
    proto_n = sum(1 for c in classifications if c["document_type"] in (
        "CLINICAL_PROTOCOL", "PROTOCOL_AMENDMENT"))
    if proto_n < 2:
        blockers.append("COMPOSITE: expected multiple protocol/amendment components for versioned packages.")

    result = CompositeAnalysisResult(
        source_document_id=source_document_id,
        source_filename=source_filename,
        source_hash=shash,
        page_inventory=[p.to_dict() for p in pages],
        boundaries=boundaries,
        classifications=classifications,
        phase="A",
        blockers=blockers,
        notes=[
            "Phase A complete: inventory and boundaries only; no CSR generation.",
            f"Detected {len(boundaries.components)} component(s).",
        ],
    )
    return result


def write_document_boundaries_json(result: CompositeAnalysisResult, path: Path) -> None:
    """Persist document_boundaries.json per master prompt."""
    payload = result.boundaries.to_dict() if result.boundaries else {}
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
