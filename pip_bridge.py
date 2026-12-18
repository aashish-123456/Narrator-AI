"""Bridge: run the Protocol Intelligence Platform pipeline from Streamlit.

The extraction engine lives in `pip-platform/apps/api/pip_api` (18 agents, the
coverage engine, the exporters). This module is the only thing that knows how to
call it, so the Streamlit UI stays a UI and none of the agent code is duplicated.

What it does that the FastAPI service does for the web app:
  * boots the engine in-process against SQLite + local object storage
  * points the LLM escalation path at Ollama (Cloud or local)
  * runs the pipeline and collects progress events for a live progress bar
  * renders each page with its regions drawn on top (the "highlighting")
  * hands back the exports the OutputGenerator agent produced

Colours match the product spec: green = extracted, yellow = needs review,
red = failed, blue = processing, grey = pending.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import os
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

# --- make the engine importable, and configure it BEFORE it is imported -------
# pip_api reads its settings at import time, so these env vars have to be set
# first or the LLM provider and database would be resolved from stale defaults.
_ENGINE = Path(__file__).parent / "pip-platform" / "apps" / "api"
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

_VAR = Path(__file__).parent / "pip-platform" / "var"
_VAR.mkdir(parents=True, exist_ok=True)

os.environ.setdefault("DATABASE_URL", f"sqlite:///{(_VAR / 'pip.db').as_posix()}")
os.environ.setdefault("STORAGE_BACKEND", "local")
os.environ.setdefault("QUEUE_BACKEND", "inprocess")
os.environ.setdefault("EVENT_BACKEND", "memory")

# Escalation path -> Ollama Cloud (vision-capable).
# IMPORTANT: these must be set BEFORE pip_api is imported because get_settings()
# is @lru_cache'd — any env var set after the first import is silently ignored.
# gemma3:12b on Ollama Cloud supports vision (multimodal), which is exactly what
# the OCRConsensus agent needs to transcribe scanned pages.
_ollama_key = os.getenv("OLLAMA_API_KEY")
if _ollama_key:
    os.environ["LLM_PROVIDER"] = "ollama"          # override 'auto' so Ollama is used
    os.environ.setdefault("OLLAMA_BASE_URL", "https://ollama.com")
    os.environ.setdefault("OLLAMA_API_KEY", _ollama_key)
    # gemma3:12b is multimodal on Ollama Cloud — it handles both text and images.
    # Override with OLLAMA_VISION_MODEL in .env to use a different model.
    os.environ["OLLAMA_MODEL"] = os.getenv("OLLAMA_VISION_MODEL", "gemma3:12b")


import fitz  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

from pip_api.adapters.events import bus  # noqa: E402
from pip_api.adapters.storage import doc_key, storage  # noqa: E402
from pip_api.db.base import init_db, session_scope  # noqa: E402

# Clear the lru_cache on get_settings() so it re-reads the env vars we just set
# above. If pip_api was already imported in a prior Streamlit run (same process),
# the cached Settings object would silently retain stale values — OLLAMA_MODEL
# would still be the old default and OCR escalation would never fire correctly.
from pip_api.config import get_settings as _get_settings  # noqa: E402
_get_settings.cache_clear()

from pip_api.db.models import (  # noqa: E402
    Document,
    DocStatus,
    ExportArtifact,
    IndexEntry,
    Organization,
    Page,
    Region,
    RegionStatus,
    User,
)
from pip_api.services.bootstrap import bootstrap_org  # noqa: E402
from pip_api.services.pipeline import run_extraction  # noqa: E402

# Region status -> (fill RGBA, outline RGB). These are the spec's colours.
STATUS_COLOURS = {
    "extracted":        ((34, 197, 94, 55),  (22, 163, 74)),    # green
    "processing":       ((59, 130, 246, 55), (37, 99, 235)),    # blue
    "needs_review":     ((234, 179, 8, 60),  (202, 138, 4)),    # yellow
    "needs_validation": ((234, 179, 8, 60),  (202, 138, 4)),    # yellow
    "failed":           ((239, 68, 68, 60),  (220, 38, 38)),    # red
    "pending":          ((148, 163, 184, 40), (100, 116, 139)),  # grey
}

CATEGORY_LABEL = {
    "text_table": "Text/Table",
    "visual": "Image",
    "diagram": "Diagram",
    "caption": "Caption",
    "index": "Index",
}


@dataclass
class RegionView:
    id: str
    page: int
    category: str
    kind: str
    status: str
    bbox: list[float]
    confidence: float
    agent: str
    escalated: bool
    notes: str | None
    reading_order: int = 0
    text: str | None = None
    table_markdown: str | None = None
    table_csv: str | None = None
    table_html: str | None = None
    table_grid: dict | None = None   # {headers: [...], rows: [[...]]}
    table_rows: int = 0
    table_cols: int = 0
    table_continues: bool = False
    description: str | None = None
    graph: dict | None = None


@dataclass
class PageView:
    number: int
    kind: str
    coverage: float
    confidence: float
    coverage_detail: dict
    regions: list[RegionView] = field(default_factory=list)


@dataclass
class ExportView:
    fmt: str
    label: str
    filename: str
    size_bytes: int
    data: bytes


@dataclass
class ExtractionResult:
    document_id: str
    filename: str
    status: str
    document_type: str | None
    source_quality: str | None
    coverage: float
    confidence: float
    page_count: int
    metadata: dict
    llm: dict
    qa: dict
    pages: list[PageView]
    index: list[dict]
    exports: list[ExportView]
    pdf_bytes: bytes

    @property
    def review_count(self) -> int:
        return sum(
            1 for p in self.pages for r in p.regions
            if r.status in ("needs_review", "failed")
        )

    def category_counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for p in self.pages:
            for r in p.regions:
                out[r.category] = out.get(r.category, 0) + 1
        return out


def extract_pdf(
    pdf_bytes: bytes,
    filename: str,
    progress: Callable[[str, float], None] | None = None,
    *,
    force: bool = False,
) -> ExtractionResult:
    """Run the full 18-agent pipeline on one PDF. Blocking; returns everything.

    Content-addressed by sha256, so re-uploading a file that was already
    extracted returns the existing result instantly rather than re-running for
    minutes. Pass ``force=True`` to discard the prior result and re-extract.

    This also closes a race that a plain delete-then-insert has: Streamlit
    re-runs the whole script whenever the browser WebSocket reconnects, so a
    reconnect during a long extraction can fire this function a second time on
    the same bytes. Reusing the committed row (and catching the unique-constraint
    collision as a fallback) makes that second call a no-op instead of a crash.
    """
    init_db()
    bootstrap_org()

    digest = hashlib.sha256(pdf_bytes).hexdigest()
    _READY = (DocStatus.COMPLETE, DocStatus.NEEDS_REVIEW)

    with session_scope() as db:
        org = db.query(Organization).filter(Organization.slug == "default").one()
        user = db.query(User).filter(User.org_id == org.id).first()
        org_id, user_id = org.id, user.id

        # Filter by org too: the unique constraint is (org_id, file_hash), and
        # .first() rather than .one_or_none() tolerates duplicate rows a past
        # race may already have left behind.
        old = (
            db.query(Document)
            .filter(Document.org_id == org_id, Document.file_hash == digest)
            .order_by(Document.created_at.desc())
            .first()
        )

        if old and old.status in _READY and not force:
            # Already extracted successfully: reuse it, no re-run, no insert.
            return _collect(old.id, pdf_bytes)

        if old:
            # A prior attempt exists but failed / is stale / a re-run was asked
            # for. Remove it (and its objects) before inserting the fresh row.
            storage().delete_prefix(f"{old.org_id}/{old.id}")
            db.delete(old)
            db.flush()

        doc_id = uuid.uuid4()
        key = doc_key(org_id, doc_id, "source", "original.pdf")
        storage().put(key, pdf_bytes)
        db.add(
            Document(
                id=doc_id, org_id=org_id, filename=filename, file_hash=digest,
                file_size=len(pdf_bytes), storage_key=key,
                status=DocStatus.QUEUED, uploaded_by=user_id,
            )
        )
        try:
            db.commit()
        except IntegrityError:
            # A concurrent script-rerun beat us to the insert. Roll back and use
            # whatever row that other run committed rather than crashing.
            db.rollback()
            other = (
                db.query(Document)
                .filter(Document.org_id == org_id, Document.file_hash == digest)
                .order_by(Document.created_at.desc())
                .first()
            )
            if other is None:
                raise
            if other.status in _READY:
                return _collect(other.id, pdf_bytes)
            doc_id = other.id  # the other run is mid-flight; fall through to wait on it

    asyncio.run(_run_with_progress(doc_id, progress))
    return _collect(doc_id, pdf_bytes)


async def _run_with_progress(doc_id, progress) -> None:
    """Drive the pipeline while draining its event bus into the progress callback."""
    if progress is None:
        await run_extraction(doc_id)
        return

    # The agents publish to the in-memory bus; subscribe before starting so no
    # early event is missed.
    stages = ["classification", "layout", "text", "ocr", "tables", "diagrams",
              "images", "captions", "index", "metadata", "validation", "export"]
    seen: set[str] = set()

    async def pump():
        try:
            async for ev in bus().subscribe(str(doc_id)):
                stage = ev.get("stage") or ""
                if stage and stage not in seen:
                    seen.add(stage)
                if ev.get("type") == "document.progress":
                    frac = min(0.97, len(seen) / len(stages))
                    progress(ev.get("message") or stage, frac)
                elif ev.get("type") == "page.updated":
                    frac = min(0.97, len(seen) / len(stages))
                    progress(f"page {ev.get('page')} — {stage}", frac)
        except asyncio.CancelledError:
            pass

    task = asyncio.create_task(pump())
    try:
        await run_extraction(doc_id)
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    progress("complete", 1.0)


def _collect(doc_id, pdf_bytes: bytes) -> ExtractionResult:
    st = storage()
    with session_scope() as db:
        doc = db.query(Document).filter(Document.id == doc_id).one()
        pages_db = (
            db.query(Page).filter(Page.document_id == doc_id)
            .order_by(Page.page_number).all()
        )

        pages: list[PageView] = []
        for p in pages_db:
            regs = (
                db.query(Region).filter(Region.page_id == p.id)
                .order_by(Region.reading_order).all()
            )
            views = []
            for r in regs:
                rv = RegionView(
                    id=str(r.id), page=p.page_number, category=r.category.value,
                    kind=r.kind.value, status=r.status.value, bbox=list(r.bbox),
                    confidence=r.confidence, agent=r.extracting_agent,
                    escalated=r.escalated, notes=r.notes,
                    reading_order=r.reading_order,
                )
                if r.text_block:
                    rv.text = r.text_block.raw_text
                if r.table:
                    rv.table_markdown = r.table.markdown
                    rv.table_csv = r.table.csv
                    rv.table_html = r.table.html
                    rv.table_grid = r.table.grid or None
                    rv.table_rows = r.table.n_rows
                    rv.table_cols = r.table.n_cols
                    rv.table_continues = bool(r.table.continues_from_id)
                if r.visual:
                    rv.description = r.visual.description
                    rv.graph = r.visual.graph or None
                if r.caption:
                    rv.text = r.caption.text
                views.append(rv)

            pages.append(
                PageView(
                    number=p.page_number, kind=p.kind.value, coverage=p.coverage_pct,
                    confidence=p.confidence, coverage_detail=p.coverage_detail or {},
                    regions=views,
                )
            )

        idx = [
            {"title": e.title, "level": e.level, "page": e.target_page, "source": e.source}
            for e in db.query(IndexEntry).filter(IndexEntry.document_id == doc_id)
            .order_by(IndexEntry.ordinal).all()
        ]

        exports = []
        for e in db.query(ExportArtifact).filter(ExportArtifact.document_id == doc_id).all():
            try:
                data = st.get(e.storage_key)
            except Exception:
                continue
            exports.append(
                ExportView(
                    fmt=e.fmt, label=e.label,
                    filename=e.storage_key.rsplit("/", 1)[-1],
                    size_bytes=e.size_bytes, data=data,
                )
            )
        # Markdown and the ZIP first -- they are what people actually want.
        order = {"markdown": 0, "zip": 1, "json": 2, "segment_pdf": 3, "csv": 4}
        exports.sort(key=lambda x: (order.get(x.fmt, 9), x.filename))

        meta = doc.doc_metadata or {}
        return ExtractionResult(
            document_id=str(doc.id), filename=doc.filename, status=doc.status.value,
            document_type=doc.document_type, source_quality=doc.source_quality,
            coverage=doc.coverage_pct, confidence=doc.confidence,
            page_count=doc.page_count, metadata=meta.get("fields", {}),
            llm=meta.get("llm", {}), qa=meta.get("qa", {}),
            pages=pages, index=idx, exports=exports, pdf_bytes=pdf_bytes,
        )


def render_page_plain(pdf_bytes: bytes, page: PageView, dpi: int = 150) -> Image.Image:
    """The page with no overlays.

    Used by the interactive viewer, which composites the regions in the browser
    so they can be hovered, selected and zoomed independently of the raster.
    """
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        pix = doc[page.number - 1].get_pixmap(dpi=dpi)
        return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")


def render_page(pdf_bytes: bytes, page: PageView, dpi: int = 110,
                show_labels: bool = True) -> Image.Image:
    """Render one page with its extracted regions drawn on top.

    This is the Streamlit stand-in for the spec's Konva.js canvas overlay. The
    bboxes are normalised 0..1, so they scale to whatever DPI we rasterise at --
    which is exactly why they were stored normalised in the first place.
    """
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        pix = doc[page.number - 1].get_pixmap(dpi=dpi)
        img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGBA")

    W, H = img.size
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    for r in page.regions:
        fill, outline = STATUS_COLOURS.get(r.status, STATUS_COLOURS["pending"])
        x0, y0, x1, y1 = r.bbox
        box = [x0 * W, y0 * H, x1 * W, y1 * H]
        if box[2] - box[0] < 1 or box[3] - box[1] < 1:
            continue
        draw.rectangle(box, fill=fill, outline=outline, width=2)

        if show_labels:
            tag = f"{CATEGORY_LABEL.get(r.category, r.category)} · {r.confidence:.0f}%"
            tw = 6.2 * len(tag) + 8
            # Keep the label on-page when the region hugs the top edge.
            ly = box[1] - 13 if box[1] > 14 else box[3] + 2
            draw.rectangle([box[0], ly, box[0] + tw, ly + 12], fill=outline)
            draw.text((box[0] + 4, ly + 1), tag, fill=(255, 255, 255, 255))

    return Image.alpha_composite(img, overlay).convert("RGB")


def provider_info() -> dict:
    """What the extraction engine will actually use, for the UI to display."""
    from pip_api.adapters.llm import build_provider

    p = build_provider()
    return {
        "provider": p.name,
        "model": p.model,
        "vision_available": p.name != "none",
    }
