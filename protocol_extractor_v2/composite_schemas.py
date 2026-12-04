"""Typed schemas for composite clinical document intelligence (Phase A–E)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class PageInventoryRow:
    source_document_id: str
    physical_pdf_page: int
    printed_page_number: str = ""
    page_text_length: int = 0
    image_count: int = 0
    text_coverage: float = 0.0
    detected_header: str = ""
    detected_footer: str = ""
    detected_document_title: str = ""
    detected_protocol_number: str = ""
    detected_version: str = ""
    detected_date: str = ""
    detected_document_type: str = ""
    boundary_candidate: bool = False
    extraction_status: str = "OK"
    confidence: float = 0.0
    validation_status: str = "PENDING"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class DocumentComponent:
    component_id: str
    document_type: str
    physical_page_start: int | None = None
    physical_page_end: int | None = None
    printed_page_start: str = ""
    printed_page_end: str = ""
    document_title: str = ""
    protocol_number: str = ""
    version: str = ""
    document_date: str = ""
    document_subtype: str = ""
    classification_confidence: float = 0.0
    regional_applicability: str = ""
    boundary_evidence: list = field(default_factory=list)
    supporting_evidence: list = field(default_factory=list)
    unresolved_questions: list = field(default_factory=list)
    validation_status: str = "PENDING"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class DocumentBoundariesReport:
    source_document_id: str
    source_hash: str = ""
    components: list = field(default_factory=list)
    page_count: int = 0

    def to_dict(self) -> dict:
        return {
            "source_document_id": self.source_document_id,
            "source_hash": self.source_hash,
            "page_count": self.page_count,
            "components": [c.to_dict() if isinstance(c, DocumentComponent) else c for c in self.components],
        }


@dataclass
class CompositeAnalysisResult:
    """Phase A output; extended in later phases."""
    source_document_id: str
    source_filename: str = ""
    source_hash: str = ""
    page_inventory: list = field(default_factory=list)
    boundaries: DocumentBoundariesReport | None = None
    classifications: list = field(default_factory=list)
    phase: str = "A"
    blockers: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "source_document_id": self.source_document_id,
            "source_filename": self.source_filename,
            "source_hash": self.source_hash,
            "phase": self.phase,
            "page_count": len(self.page_inventory),
            "boundaries": self.boundaries.to_dict() if self.boundaries else None,
            "classifications": self.classifications,
            "blockers": self.blockers,
            "notes": self.notes,
        }
