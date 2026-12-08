"""Domain + enterprise schema.

Two halves that meet at `documents`:

  ENTERPRISE   organizations -> users -> api_keys -> audit_log
               (who may do what, and what they did)

  EXTRACTION   documents -> pages -> regions -> {text_blocks, tables,
               visual_artifacts, captions}  + index_entries + agent_runs
               (what was extracted, by which agent, from which pixels)

Every extracted artifact is reachable from a region, and every region carries
(page, bbox, agent, confidence) -- that is the traceability guarantee.
"""
from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, Vector


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def PK() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid(as_uuid=True), primary_key=True, default=_uuid)


def _enum(e, name):
    # native_enum=False -> VARCHAR + CHECK; portable and cheap to extend.
    return Enum(e, name=name, native_enum=False, values_callable=lambda x: [i.value for i in x])


# --------------------------------------------------------------------------
# Enumerations
# --------------------------------------------------------------------------
class Role(str, enum.Enum):
    """RBAC roles, ordered by privilege. Checked via rbac.require()."""

    VIEWER = "viewer"        # read extractions + exports
    ANNOTATOR = "annotator"  # + submit human review corrections
    OPERATOR = "operator"    # + upload, re-extract, manage batches
    ADMIN = "admin"          # + users, API keys, org settings
    OWNER = "owner"          # + billing, delete org


class DocStatus(str, enum.Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    NEEDS_REVIEW = "needs_review"
    COMPLETE = "complete"
    FAILED = "failed"


class PageKind(str, enum.Enum):
    NATIVE = "native"        # embedded text layer, trustworthy
    SCANNED = "scanned"      # raster only, OCR mandatory
    HYBRID = "hybrid"        # text layer + raster regions
    BLANK = "blank"


class RegionCategory(str, enum.Enum):
    """The three extraction categories the product contracts on.

    TEXT_TABLE      text + tables      (one category, per spec)
    VISUAL/DIAGRAM/CAPTION             (images, flowcharts, diagrams, captions)
    INDEX           TOC / bookmarks    (extracted separately, per spec)
    """

    TEXT_TABLE = "text_table"
    VISUAL = "visual"
    DIAGRAM = "diagram"
    CAPTION = "caption"
    INDEX = "index"


class RegionKind(str, enum.Enum):
    """Fine-grained layout label inside a category."""

    TITLE = "title"
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST = "list"
    TABLE = "table"
    FIGURE = "figure"
    FLOWCHART = "flowchart"
    CAPTION = "caption"
    HEADER = "header"
    FOOTER = "footer"
    FOOTNOTE = "footnote"
    EQUATION = "equation"
    TOC_ENTRY = "toc_entry"
    UNKNOWN = "unknown"


class RegionStatus(str, enum.Enum):
    PENDING = "pending"              # gray  - detected, not yet extracted
    PROCESSING = "processing"        # blue  - agent working
    NEEDS_VALIDATION = "needs_validation"  # yellow
    EXTRACTED = "extracted"          # green - done, above threshold
    NEEDS_REVIEW = "needs_review"    # yellow - below threshold, human queue
    FAILED = "failed"                # red


# --------------------------------------------------------------------------
# Enterprise: tenancy, identity, access, audit
# --------------------------------------------------------------------------
class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = PK()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    settings: Mapped[dict] = mapped_column(default=dict)
    # Cost governance: refuse work once the org's monthly LLM spend is exhausted.
    monthly_page_quota: Mapped[int] = mapped_column(Integer, default=100_000)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    users: Mapped[list["User"]] = relationship(back_populates="org", cascade="all, delete-orphan")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("org_id", "email", name="uq_user_org_email"),)

    id: Mapped[uuid.UUID] = PK()
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    full_name: Mapped[str | None] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[Role] = mapped_column(_enum(Role, "role"), default=Role.VIEWER)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    org: Mapped[Organization] = relationship(back_populates="users")


class ApiKey(Base):
    """Machine credentials for the API-first integration path.

    Only a hash is stored; the plaintext `pip_sk_...` is shown exactly once at
    creation. Scopes are a subset of the holder's role permissions.
    """

    __tablename__ = "api_keys"

    id: Mapped[uuid.UUID] = PK()
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), index=True, nullable=False)  # lookup shard
    key_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[Role] = mapped_column(_enum(Role, "role"), default=Role.OPERATOR)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AuditLog(Base):
    """Append-only. Every state-changing action, with before/after snapshots.

    This is the 21 CFR Part 11 / GxP surface: who changed what, when, and what
    the value was before they touched it. Never UPDATE or DELETE rows here.
    """

    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = PK()
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    actor_label: Mapped[str] = mapped_column(String(255), default="system")
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    target_table: Mapped[str] = mapped_column(String(60), nullable=False)
    target_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), index=True)
    before_state: Mapped[dict] = mapped_column(default=dict)
    after_state: Mapped[dict] = mapped_column(default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


# --------------------------------------------------------------------------
# Extraction domain
# --------------------------------------------------------------------------
class Batch(Base):
    """Multi-document submission. Progress is the mean of member coverage."""

    __tablename__ = "batches"

    id: Mapped[uuid.UUID] = PK()
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    documents: Mapped[list["Document"]] = relationship(back_populates="batch")


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("org_id", "file_hash", name="uq_doc_org_hash"),
        Index("ix_documents_org_status", "org_id", "status"),
    )

    id: Mapped[uuid.UUID] = PK()
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    batch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("batches.id", ondelete="SET NULL"))
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # sha256; dedupe key
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=0)

    status: Mapped[DocStatus] = mapped_column(_enum(DocStatus, "doc_status"), default=DocStatus.QUEUED)
    document_type: Mapped[str | None] = mapped_column(String(50))   # protocol | sap | ib | crf | ...
    source_quality: Mapped[str | None] = mapped_column(String(30))
    coverage_pct: Mapped[float] = mapped_column(Float, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    doc_metadata: Mapped[dict] = mapped_column(default=dict)  # protocol no, sponsor, phase...
    error: Mapped[str | None] = mapped_column(Text)

    uploaded_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    batch: Mapped[Batch | None] = relationship(back_populates="documents")
    pages: Mapped[list["Page"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", order_by="Page.page_number"
    )


class Page(Base):
    __tablename__ = "pages"
    __table_args__ = (UniqueConstraint("document_id", "page_number", name="uq_page_doc_num"),)

    id: Mapped[uuid.UUID] = PK()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-based
    kind: Mapped[PageKind] = mapped_column(_enum(PageKind, "page_kind"), default=PageKind.NATIVE)
    width: Mapped[float] = mapped_column(Float, default=0.0)   # PDF points
    height: Mapped[float] = mapped_column(Float, default=0.0)
    rotation: Mapped[int] = mapped_column(Integer, default=0)
    raster_key: Mapped[str | None] = mapped_column(String(512))  # rendered PNG in object store

    # Coverage is per-category so a page cannot be "done" while its images lag.
    coverage_pct: Mapped[float] = mapped_column(Float, default=0.0)
    coverage_detail: Mapped[dict] = mapped_column(default=dict)  # {text:100, tables:100, ...}
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[RegionStatus] = mapped_column(
        _enum(RegionStatus, "region_status"), default=RegionStatus.PENDING
    )

    document: Mapped[Document] = relationship(back_populates="pages")
    regions: Mapped[list["Region"]] = relationship(
        back_populates="page", cascade="all, delete-orphan", order_by="Region.reading_order"
    )


class Region(Base):
    """A rectangle of a page, owned by exactly one agent, in exactly one state.

    `bbox` is normalised [x0, y0, x1, y1] in 0..1 of page width/height, so the
    frontend overlay is resolution- and zoom-independent.
    """

    __tablename__ = "regions"
    __table_args__ = (
        CheckConstraint("confidence >= 0 AND confidence <= 100", name="ck_region_conf"),
        Index("ix_regions_page_order", "page_id", "reading_order"),
    )

    id: Mapped[uuid.UUID] = PK()
    page_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    category: Mapped[RegionCategory] = mapped_column(_enum(RegionCategory, "region_category"))
    kind: Mapped[RegionKind] = mapped_column(_enum(RegionKind, "region_kind"), default=RegionKind.UNKNOWN)
    status: Mapped[RegionStatus] = mapped_column(
        _enum(RegionStatus, "region_status"), default=RegionStatus.PENDING
    )
    bbox: Mapped[list] = mapped_column(nullable=False)  # normalised [x0,y0,x1,y1]
    reading_order: Mapped[int] = mapped_column(Integer, default=0)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    extracting_agent: Mapped[str] = mapped_column(String(60), default="pending")
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)  # went to vision LLM
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    page: Mapped[Page] = relationship(back_populates="regions")
    text_block: Mapped["TextBlock | None"] = relationship(
        back_populates="region", cascade="all, delete-orphan", uselist=False
    )
    table: Mapped["TableArtifact | None"] = relationship(
        back_populates="region", cascade="all, delete-orphan", uselist=False
    )
    visual: Mapped["VisualArtifact | None"] = relationship(
        back_populates="region", cascade="all, delete-orphan", uselist=False
    )
    caption: Mapped["Caption | None"] = relationship(
        back_populates="region",
        cascade="all, delete-orphan",
        uselist=False,
        foreign_keys="Caption.region_id",
    )


class TextBlock(Base):
    __tablename__ = "text_blocks"

    id: Mapped[uuid.UUID] = PK()
    region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regions.id", ondelete="CASCADE"), unique=True)
    raw_text: Mapped[str] = mapped_column(Text, default="")
    markdown: Mapped[str] = mapped_column(Text, default="")
    ocr_engines: Mapped[dict] = mapped_column(default=dict)  # per-engine text + confidence (voting audit)
    embedding: Mapped[list | None] = mapped_column(Vector(1536), nullable=True)

    region: Mapped[Region] = relationship(back_populates="text_block")


class TableArtifact(Base):
    __tablename__ = "tables"

    id: Mapped[uuid.UUID] = PK()
    region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regions.id", ondelete="CASCADE"), unique=True)
    n_rows: Mapped[int] = mapped_column(Integer, default=0)
    n_cols: Mapped[int] = mapped_column(Integer, default=0)
    html: Mapped[str] = mapped_column(Text, default="")
    markdown: Mapped[str] = mapped_column(Text, default="")
    csv: Mapped[str] = mapped_column(Text, default="")
    grid: Mapped[dict] = mapped_column(default=dict)  # {headers:[...], rows:[[cell,...]]}
    # Multi-page tables: the continuation points at its head.
    continues_from_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tables.id", ondelete="SET NULL")
    )
    is_rotated: Mapped[bool] = mapped_column(Boolean, default=False)
    footnotes: Mapped[list] = mapped_column(default=list)

    region: Mapped[Region] = relationship(back_populates="table")


class VisualArtifact(Base):
    """Images, figures, flowcharts, diagrams.

    `graph` holds the node/edge decomposition when a vision agent interprets a
    flowchart (CONSORT, study schema, visit flow) -- that is what makes a
    diagram queryable rather than just a PNG.
    """

    __tablename__ = "visual_artifacts"

    id: Mapped[uuid.UUID] = PK()
    region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regions.id", ondelete="CASCADE"), unique=True)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)  # cropped PNG
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    diagram_type: Mapped[str | None] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(Text, default="")  # VLM description
    ocr_text: Mapped[str] = mapped_column(Text, default="")     # text burned into the image
    graph: Mapped[dict] = mapped_column(default=dict)           # {nodes:[], edges:[]}

    region: Mapped[Region] = relationship(back_populates="visual")


class Caption(Base):
    __tablename__ = "captions"

    id: Mapped[uuid.UUID] = PK()
    region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regions.id", ondelete="CASCADE"), unique=True)
    # The figure/table this caption describes. NULL = orphan (flagged for review).
    target_region_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("regions.id", ondelete="SET NULL")
    )
    label: Mapped[str | None] = mapped_column(String(80))  # "Figure 8", "Table 3"
    text: Mapped[str] = mapped_column(Text, default="")
    link_confidence: Mapped[float] = mapped_column(Float, default=0.0)

    region: Mapped[Region] = relationship(back_populates="caption", foreign_keys=[region_id])


class IndexEntry(Base):
    """TOC / bookmark tree. Extracted as its own category, per spec."""

    __tablename__ = "index_entries"

    id: Mapped[uuid.UUID] = PK()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("index_entries.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[int] = mapped_column(Integer, default=1)
    target_page: Mapped[int | None] = mapped_column(Integer)
    ordinal: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(30), default="outline")  # outline | parsed | inferred


class AgentRun(Base):
    """Per-agent telemetry: latency, tokens, cost, failure. Powers the ops
    dashboard and the per-document cost analytics."""

    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_runs_doc", "document_id", "started_at"),)

    id: Mapped[uuid.UUID] = PK()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    page_number: Mapped[int | None] = mapped_column(Integer)
    agent: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok | failed | skipped
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    llm_provider: Mapped[str | None] = mapped_column(String(30))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ExportArtifact(Base):
    __tablename__ = "exports"

    id: Mapped[uuid.UUID] = PK()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    fmt: Mapped[str] = mapped_column(String(20), nullable=False)  # markdown|json|zip|segment_pdf|csv
    label: Mapped[str] = mapped_column(String(200), default="")
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
