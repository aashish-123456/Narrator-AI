"""Upload, inspect, re-extract, export."""
from __future__ import annotations

import hashlib
import io
import uuid
from datetime import datetime, timezone

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from ...adapters.queue import queue
from ...adapters.storage import doc_key, storage
from ...core import audit
from ...core.rbac import Permission, require
from ...db.models import (
    Document,
    DocStatus,
    ExportArtifact,
    IndexEntry,
    Page,
    Region,
    RegionStatus,
)
from ...schemas.models import (
    CoverageReport,
    DocumentDetail,
    DocumentOut,
    ExportOut,
    PageOut,
    RegionDetail,
)
from ..deps import Principal, client_ip, get_db, get_principal

router = APIRouter(prefix="/documents", tags=["documents"])

MAX_BYTES = 300 * 1024 * 1024  # 300 MB


def _get_doc(db: Session, doc_id: uuid.UUID, principal: Principal) -> Document:
    doc = (
        db.query(Document)
        .options(selectinload(Document.pages).selectinload(Page.regions))
        .filter(Document.id == doc_id)
        .one_or_none()
    )
    # Tenancy is enforced on every read: a document from another org is a 404,
    # not a 403 -- a 403 would confirm the id exists.
    if doc is None or doc.org_id != principal.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc


def _content_disposition(kind: str, filename: str | None) -> str:
    """L3: RFC 6266 header. The ASCII fallback has quotes, backslashes and control characters
    removed (no header/parameter injection); the real name goes in RFC 5987 filename*."""
    import re as _re
    from urllib.parse import quote as _quote
    name = (filename or "download").strip() or "download"
    ascii_name = _re.sub(r'[\x00-\x1f\x7f"\\;]', "_", name).encode("ascii", "replace").decode("ascii")
    return f"{kind}; filename=\"{ascii_name}\"; filename*=UTF-8''{_quote(name, safe='')}"


@router.post("", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def upload(
    request: Request,
    file: UploadFile = File(...),
    batch_id: uuid.UUID | None = Query(default=None),
    principal: Principal = Depends(require(Permission.DOC_WRITE)),
    db: Session = Depends(get_db),
):
    # M3: read in 1 MB chunks with a running byte count so an oversized upload is rejected as soon
    # as it passes MAX_BYTES, instead of being held whole in memory before the size check.
    buf = bytearray()
    while True:
        chunk = await file.read(1 << 20)
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > MAX_BYTES:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File exceeds 300 MB")
    raw = bytes(buf)
    del buf
    if not raw:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    if not raw.startswith(b"%PDF"):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Not a PDF")

    digest = hashlib.sha256(raw).hexdigest()

    # Content-addressed dedupe: re-uploading the same bytes returns the existing
    # extraction instead of paying for it twice.
    existing = (
        db.query(Document)
        .filter(Document.org_id == principal.org_id, Document.file_hash == digest)
        .one_or_none()
    )
    if existing:
        return DocumentOut.model_validate(existing)

    import fitz

    try:
        with fitz.open(stream=raw, filetype="pdf") as probe:
            if probe.is_encrypted and not probe.authenticate(""):
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "PDF is password-protected")
            page_count = probe.page_count
    except HTTPException:
        raise
    except Exception as e:
        # L4: log the detail server-side; never echo parser internals to the client
        import logging
        logging.getLogger("pip.documents").warning("unreadable PDF upload: %s", e)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Corrupt or unreadable PDF")

    doc_id = uuid.uuid4()
    key = doc_key(principal.org_id, doc_id, "source", "original.pdf")
    storage().put(key, raw)

    doc = Document(
        id=doc_id,
        org_id=principal.org_id,
        batch_id=batch_id,
        filename=file.filename or "document.pdf",
        file_hash=digest,
        file_size=len(raw),
        storage_key=key,
        page_count=page_count,
        status=DocStatus.QUEUED,
        uploaded_by=principal.id,
    )
    db.add(doc)
    audit.record(
        db, org_id=principal.org_id, action="document.upload", target_table="documents",
        target_id=doc.id, actor_id=principal.id, actor_label=principal.label,
        after={"filename": doc.filename, "pages": page_count, "sha256": digest},
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(doc)

    await queue().enqueue(doc.id)
    return DocumentOut.model_validate(doc)


@router.get("", response_model=list[DocumentOut])
def list_documents(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, le=200),
    offset: int = 0,
    principal: Principal = Depends(require(Permission.DOC_READ)),
    db: Session = Depends(get_db),
):
    q = db.query(Document).filter(Document.org_id == principal.org_id)
    if status_filter:
        q = q.filter(Document.status == status_filter)
    rows = q.order_by(Document.created_at.desc()).offset(offset).limit(limit).all()
    return [DocumentOut.model_validate(d) for d in rows]


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(
    doc_id: uuid.UUID,
    principal: Principal = Depends(require(Permission.DOC_READ)),
    db: Session = Depends(get_db),
):
    doc = _get_doc(db, doc_id, principal)
    out = DocumentDetail.model_validate(doc)
    out.pages = [PageOut.model_validate(p) for p in doc.pages]
    return out


@router.get("/{doc_id}/pdf")
def get_pdf(
    doc_id: uuid.UUID,
    principal: Principal = Depends(require(Permission.DOC_READ)),
    db: Session = Depends(get_db),
):
    """Source PDF, streamed to the viewer."""
    doc = _get_doc(db, doc_id, principal)
    data = storage().get(doc.storage_key)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": _content_disposition("inline", doc.filename)},
    )


@router.get("/{doc_id}/regions/{region_id}", response_model=RegionDetail)
def get_region(
    doc_id: uuid.UUID,
    region_id: uuid.UUID,
    principal: Principal = Depends(require(Permission.DOC_READ)),
    db: Session = Depends(get_db),
):
    """Everything extracted from one rectangle. Backs the click-a-region panel."""
    doc = _get_doc(db, doc_id, principal)
    for page in doc.pages:
        for r in page.regions:
            if r.id != region_id:
                continue
            out = RegionDetail.model_validate(r)
            out.page_number = page.page_number
            if r.text_block:
                out.text = r.text_block.raw_text
                out.markdown = r.text_block.markdown
                out.ocr_engines = r.text_block.ocr_engines or {}
            if r.table:
                out.table = {
                    "rows": r.table.n_rows, "cols": r.table.n_cols,
                    "markdown": r.table.markdown, "html": r.table.html,
                    "csv": r.table.csv, "grid": r.table.grid,
                    "is_rotated": r.table.is_rotated, "footnotes": r.table.footnotes,
                    "continues_from": str(r.table.continues_from_id) if r.table.continues_from_id else None,
                }
            if r.visual:
                out.visual = {
                    "storage_key": r.visual.storage_key,
                    "diagram_type": r.visual.diagram_type,
                    "description": r.visual.description,
                    "text_in_image": r.visual.ocr_text,
                    "graph": r.visual.graph,
                }
            if r.caption:
                out.caption = {
                    "label": r.caption.label, "text": r.caption.text,
                    "target_region_id": str(r.caption.target_region_id) if r.caption.target_region_id else None,
                    "link_confidence": r.caption.link_confidence,
                }
            return out
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Region not found")


@router.get("/{doc_id}/figures/{region_id}")
def get_figure(
    doc_id: uuid.UUID,
    region_id: uuid.UUID,
    principal: Principal = Depends(require(Permission.DOC_READ)),
    db: Session = Depends(get_db),
):
    doc = _get_doc(db, doc_id, principal)
    for page in doc.pages:
        for r in page.regions:
            if r.id == region_id and r.visual:
                return Response(storage().get(r.visual.storage_key), media_type="image/png")
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Figure not found")


@router.get("/{doc_id}/coverage", response_model=CoverageReport)
def coverage(
    doc_id: uuid.UUID,
    principal: Principal = Depends(require(Permission.DOC_READ)),
    db: Session = Depends(get_db),
):
    doc = _get_doc(db, doc_id, principal)
    qa = (doc.doc_metadata or {}).get("qa", {})
    llm = (doc.doc_metadata or {}).get("llm", {})
    return CoverageReport(
        document_id=doc.id,
        coverage_pct=doc.coverage_pct,
        confidence=doc.confidence,
        pages=[
            {
                "page": p.page_number,
                "kind": p.kind.value,
                "coverage_pct": p.coverage_pct,
                "detail": p.coverage_detail,
                "confidence": p.confidence,
                "regions": len(p.regions),
            }
            for p in doc.pages
        ],
        issues=qa.get("issues", []),
        review_queue_size=qa.get("review_queue_size", 0),
        llm_calls=llm.get("calls", 0),
        llm_cost_usd=llm.get("cost_usd", 0.0),
    )


@router.post("/{doc_id}/reextract", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def reextract(
    doc_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require(Permission.DOC_WRITE)),
    db: Session = Depends(get_db),
):
    """Re-run the pipeline. Wipes derived state; the source PDF is untouched."""
    doc = _get_doc(db, doc_id, principal)
    if doc.status == DocStatus.PROCESSING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Document is already being processed")

    before = audit.snapshot(doc, ["status", "coverage_pct", "confidence"])

    # Pages cascade to regions and their artifacts; exports and the index are
    # keyed off the document directly.
    for p in list(doc.pages):
        db.delete(p)
    db.query(IndexEntry).filter(IndexEntry.document_id == doc.id).delete()
    db.query(ExportArtifact).filter(ExportArtifact.document_id == doc.id).delete()
    storage().delete_prefix(f"{doc.org_id}/{doc.id}/exports")

    doc.status = DocStatus.QUEUED
    doc.coverage_pct = 0.0
    doc.confidence = 0.0
    doc.error = None
    doc.completed_at = None
    audit.record(
        db, org_id=principal.org_id, action="document.reextract", target_table="documents",
        target_id=doc.id, actor_id=principal.id, actor_label=principal.label,
        before=before, after={"status": "queued"}, ip=client_ip(request),
    )
    db.commit()
    db.refresh(doc)

    await queue().enqueue(doc.id)
    return DocumentOut.model_validate(doc)


@router.get("/{doc_id}/exports", response_model=list[ExportOut])
def list_exports(
    doc_id: uuid.UUID,
    principal: Principal = Depends(require(Permission.EXPORT_READ)),
    db: Session = Depends(get_db),
):
    doc = _get_doc(db, doc_id, principal)
    rows = (
        db.query(ExportArtifact)
        .filter(ExportArtifact.document_id == doc.id)
        .order_by(ExportArtifact.fmt, ExportArtifact.label)
        .all()
    )
    return [ExportOut.model_validate(e) for e in rows]


_MEDIA = {
    "markdown": ("text/markdown", ".md"),
    "json": ("application/json", ".json"),
    "csv": ("text/csv", ".csv"),
    "zip": ("application/zip", ".zip"),
    "segment_pdf": ("application/pdf", ".pdf"),
}


@router.get("/{doc_id}/exports/{export_id}/download")
def download_export(
    doc_id: uuid.UUID,
    export_id: uuid.UUID,
    principal: Principal = Depends(require(Permission.EXPORT_READ)),
    db: Session = Depends(get_db),
):
    doc = _get_doc(db, doc_id, principal)
    exp = (
        db.query(ExportArtifact)
        .filter(ExportArtifact.id == export_id, ExportArtifact.document_id == doc.id)
        .one_or_none()
    )
    if exp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Export not found")

    media, ext = _MEDIA.get(exp.fmt, ("application/octet-stream", ""))
    name = exp.storage_key.rsplit("/", 1)[-1]
    data = storage().get(exp.storage_key)
    return StreamingResponse(
        io.BytesIO(data),
        media_type=media,
        headers={"Content-Disposition": _content_disposition("attachment", name)},
    )


@router.delete("/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    doc_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require(Permission.DOC_WRITE)),
    db: Session = Depends(get_db),
):
    doc = _get_doc(db, doc_id, principal)
    audit.record(
        db, org_id=principal.org_id, action="document.delete", target_table="documents",
        target_id=doc.id, actor_id=principal.id, actor_label=principal.label,
        before=audit.snapshot(doc), ip=client_ip(request),
    )
    storage().delete_prefix(f"{doc.org_id}/{doc.id}")
    db.delete(doc)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
