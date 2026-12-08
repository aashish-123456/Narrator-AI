"""Wire contracts. These types are mirrored in the frontend (apps/web/src/types.ts)."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- auth
class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: "UserOut"
    permissions: list[str]


class UserOut(ORMModel):
    id: uuid.UUID
    email: str
    full_name: str | None = None
    role: str
    is_active: bool
    created_at: datetime


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, description="Minimum 10 characters")
    full_name: str | None = None
    role: str = "viewer"


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    role: str = "operator"
    expires_in_days: int | None = None


class ApiKeyOut(ORMModel):
    id: uuid.UUID
    name: str
    prefix: str
    role: str
    is_active: bool
    created_at: datetime
    last_used_at: datetime | None = None
    expires_at: datetime | None = None


class ApiKeyCreated(ApiKeyOut):
    # Returned exactly once, at creation. Never retrievable again.
    plaintext_key: str


# ---------------------------------------------------------------- documents
class DocumentOut(ORMModel):
    id: uuid.UUID
    filename: str
    file_size: int
    page_count: int
    status: str
    document_type: str | None = None
    source_quality: str | None = None
    coverage_pct: float
    confidence: float
    error: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class DocumentDetail(DocumentOut):
    doc_metadata: dict = {}
    pages: list["PageOut"] = []


class PageOut(ORMModel):
    id: uuid.UUID
    page_number: int
    kind: str
    width: float
    height: float
    rotation: int
    coverage_pct: float
    coverage_detail: dict = {}
    confidence: float
    status: str
    regions: list["RegionOut"] = []


class RegionOut(ORMModel):
    id: uuid.UUID
    category: str
    kind: str
    status: str
    bbox: list[float]
    reading_order: int
    confidence: float
    extracting_agent: str
    escalated: bool
    notes: str | None = None


class RegionDetail(RegionOut):
    """Everything extracted from one rectangle, plus its provenance."""

    page_number: int
    text: str | None = None
    markdown: str | None = None
    ocr_engines: dict = {}
    table: dict | None = None
    visual: dict | None = None
    caption: dict | None = None


class ReviewSubmit(BaseModel):
    """A human correction. Recorded in the audit log with a before/after snapshot."""

    status: str | None = Field(default=None, description="extracted | needs_review | failed")
    corrected_text: str | None = None
    corrected_markdown: str | None = None
    corrected_table: dict | None = None
    note: str | None = None


class CoverageReport(BaseModel):
    document_id: uuid.UUID
    coverage_pct: float
    confidence: float
    pages: list[dict]
    issues: list[dict]
    review_queue_size: int
    llm_calls: int
    llm_cost_usd: float


class ExportOut(ORMModel):
    id: uuid.UUID
    fmt: str
    label: str
    size_bytes: int
    created_at: datetime


class AuditOut(ORMModel):
    id: uuid.UUID
    actor_label: str
    action: str
    target_table: str
    target_id: uuid.UUID | None = None
    before_state: dict = {}
    after_state: dict = {}
    ip_address: str | None = None
    created_at: datetime


class BatchCreate(BaseModel):
    name: str


class MetricsOut(BaseModel):
    documents: dict
    pages: dict
    agents: list[dict]
    cost: dict
    queue_depth: int


TokenResponse.model_rebuild()
DocumentDetail.model_rebuild()
PageOut.model_rebuild()
