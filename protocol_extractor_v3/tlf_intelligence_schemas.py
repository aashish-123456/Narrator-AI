"""Schemas for Advanced TLF Intelligence (detection ≠ classification ≠ identity)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class TableCategory(str, Enum):
    EFFICACY_RESULTS = "EFFICACY_RESULTS"
    SAFETY_RESULTS = "SAFETY_RESULTS"
    DEMOGRAPHICS_BASELINE = "DEMOGRAPHICS_BASELINE"
    PARTICIPANT_DISPOSITION = "PARTICIPANT_DISPOSITION"
    PHARMACOKINETIC_RESULTS = "PHARMACOKINETIC_RESULTS"
    PROTOCOL_DESIGN = "PROTOCOL_DESIGN"
    SCHEDULE_OF_ASSESSMENTS = "SCHEDULE_OF_ASSESSMENTS"
    ELIGIBILITY_CRITERIA = "ELIGIBILITY_CRITERIA"
    SAFETY_MONITORING_GUIDANCE = "SAFETY_MONITORING_GUIDANCE"
    SAP_STATISTICAL_METHODOLOGY = "SAP_STATISTICAL_METHODOLOGY"
    SUPPLEMENTARY_RESULTS = "SUPPLEMENTARY_RESULTS"
    OTHER = "OTHER"
    UNRESOLVED = "UNRESOLVED"


class ReviewStatus(str, Enum):
    DETECTED = "DETECTED"
    EXTRACTED = "EXTRACTED"
    CLASSIFIED = "CLASSIFIED"
    IDENTITY_VERIFIED = "IDENTITY_VERIFIED"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    EXTRACTION_FAILED = "EXTRACTION_FAILED"


RESULTS_TLF_CATEGORIES = frozenset({
    TableCategory.EFFICACY_RESULTS,
    TableCategory.SAFETY_RESULTS,
    TableCategory.DEMOGRAPHICS_BASELINE,
    TableCategory.PARTICIPANT_DISPOSITION,
    TableCategory.PHARMACOKINETIC_RESULTS,
    TableCategory.SUPPLEMENTARY_RESULTS,
})


@dataclass
class DetectionSignals:
    structural: bool = False
    text_layout: bool = False
    ocr_assisted: bool = False
    caption: bool = False
    clinical_terminology: bool = False
    methods: list[str] = field(default_factory=list)
    structural_detail: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class TableIntelligenceRecord:
    table_id: str
    study_id: str = ""
    component_id: str = ""
    component_type: str = ""
    component_version: str = ""
    physical_pages: list[int] = field(default_factory=list)
    printed_pages: list[str] = field(default_factory=list)
    table_number: str = ""
    caption: str = ""
    section_heading: str = ""
    table_category: str = TableCategory.UNRESOLVED.value
    analysis_population: str = ""
    endpoint: str = ""
    detection_methods: list[str] = field(default_factory=list)
    extraction_confidence: float = 0.0
    structural_confidence: float = 0.0
    semantic_confidence: float = 0.0
    identity_confidence: float = 0.0
    continuation_group_id: str = ""
    results_tlf_classification: str = ""  # CANDIDATE | NOT_RESULTS | UNRESOLVED
    inclusion_decision: str = "PENDING"  # INCLUDE | EXCLUDE | PENDING
    exclusion_reason: str = ""
    review_status: str = ReviewStatus.DETECTED.value
    evidence_locations: list[str] = field(default_factory=list)
    content_hash: str = ""
    bbox: tuple[float, float, float, float] | None = None
    classification_rationale: list[str] = field(default_factory=list)
    identity_evidence: list[str] = field(default_factory=list)
    regional_applicability: str = ""
    cross_refs_out: list[str] = field(default_factory=list)
    cross_refs_in: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        if self.bbox:
            d["bbox"] = list(self.bbox)
        return d


@dataclass
class TlfIntelligenceResult:
    source_hash: str = ""
    source_filename: str = ""
    records: list[TableIntelligenceRecord] = field(default_factory=list)
    page_detection: list[dict] = field(default_factory=list)
    continuation_groups: list[dict] = field(default_factory=list)
    cross_reference_graph: dict = field(default_factory=dict)
    selection_manifest: dict = field(default_factory=dict)
    summary: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "source_hash": self.source_hash,
            "source_filename": self.source_filename,
            "records": [r.to_dict() for r in self.records],
            "page_detection": self.page_detection,
            "continuation_groups": self.continuation_groups,
            "cross_reference_graph": self.cross_reference_graph,
            "selection_manifest": self.selection_manifest,
            "summary": self.summary,
        }
