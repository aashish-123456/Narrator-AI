"""Human-in-the-loop review.

Every correction is an audited, reversible event: we snapshot the machine's
output before overwriting it, so "what did the AI actually say before a human
changed it?" is always answerable. On a regulated document that question gets
asked, and "we overwrote it" is not an acceptable answer.

Correcting a region also re-scores its page's coverage immediately, so the
dashboard reflects human work without waiting for a re-extraction.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session, selectinload

from ...core import audit
from ...core.rbac import Permission, require
from ...db.models import (
    Document,
    DocStatus,
    Page,
    Region,
    RegionStatus,
    TableArtifact,
    TextBlock,
)
from ...schemas.models import RegionOut, ReviewSubmit
from ..deps import Principal, client_ip, get_db, get_principal

router = APIRouter(prefix="/review", tags=["review"])


@router.get("/queue", response_model=list[dict])
def review_queue(
    document_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=100, le=500),
    principal: Principal = Depends(require(Permission.DOC_READ)),
    db: Session = Depends(get_db),
):
    """Regions the pipeline is not confident about, worst first.

    Ordering by ascending confidence is the whole point: a reviewer's time is
    the scarcest resource in the system, so it goes to the least trustworthy
    extraction first, not to whatever happens to be on page 1.
    """
    q = (
        db.query(Region, Page, Document)
        .join(Page, Region.page_id == Page.id)
        .join(Document, Page.document_id == Document.id)
        .filter(
            Document.org_id == principal.org_id,
            Region.status.in_([RegionStatus.NEEDS_REVIEW, RegionStatus.FAILED]),
        )
    )
    if document_id:
        q = q.filter(Document.id == document_id)

    rows = q.order_by(Region.confidence.asc()).limit(limit).all()
    return [
        {
            "region_id": str(r.id),
            "document_id": str(d.id),
            "filename": d.filename,
            "page": p.page_number,
            "category": r.category.value,
            "kind": r.kind.value,
            "status": r.status.value,
            "confidence": r.confidence,
            "agent": r.extracting_agent,
            "bbox": r.bbox,
            "notes": r.notes,
            "preview": (r.text_block.raw_text[:180] if r.text_block else None),
        }
        for r, p, d in rows
    ]


@router.post("/regions/{region_id}", response_model=RegionOut)
def submit_review(
    region_id: uuid.UUID,
    body: ReviewSubmit,
    request: Request,
    principal: Principal = Depends(require(Permission.REVIEW_SUBMIT)),
    db: Session = Depends(get_db),
):
    row = (
        db.query(Region, Page, Document)
        .join(Page, Region.page_id == Page.id)
        .join(Document, Page.document_id == Document.id)
        .filter(Region.id == region_id, Document.org_id == principal.org_id)
        .one_or_none()
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Region not found")
    region, page, doc = row

    before = {
        "region": audit.snapshot(region, ["status", "confidence", "extracting_agent", "notes"]),
        "text": audit.snapshot(region.text_block, ["raw_text", "markdown"]) if region.text_block else {},
        "table": audit.snapshot(region.table, ["grid", "markdown"]) if region.table else {},
    }

    if body.corrected_text is not None or body.corrected_markdown is not None:
        tb = region.text_block or TextBlock(region_id=region.id)
        if body.corrected_text is not None:
            tb.raw_text = body.corrected_text
        if body.corrected_markdown is not None:
            tb.markdown = body.corrected_markdown
        elif body.corrected_text is not None:
            tb.markdown = body.corrected_text
        tb.ocr_engines = {**(tb.ocr_engines or {}), "human": {"confidence": 100.0}}
        db.add(tb)

    if body.corrected_table is not None:
        art = region.table or TableArtifact(region_id=region.id)
        grid = body.corrected_table
        headers = [str(h) for h in grid.get("headers", [])]
        rows_ = [[str(c) for c in r] for r in grid.get("rows", [])]
        art.grid = {"headers": headers, "rows": rows_}
        art.n_rows, art.n_cols = len(rows_), len(headers)
        md = []
        if headers:
            md.append("| " + " | ".join(headers) + " |")
            md.append("|" + "|".join([" --- "] * len(headers)) + "|")
        for r_ in rows_:
            md.append("| " + " | ".join(r_) + " |")
        art.markdown = "\n".join(md)
        db.add(art)

    if body.status:
        try:
            region.status = RegionStatus(body.status)
        except ValueError:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Invalid status '{body.status}'")
    else:
        region.status = RegionStatus.EXTRACTED

    # A human-verified region is 100% by definition, and we say so explicitly:
    # the agent field changes to `human:<email>` so provenance never claims a
    # model produced text that a person actually wrote.
    if region.status == RegionStatus.EXTRACTED:
        region.confidence = 100.0
        region.extracting_agent = f"human:{principal.label}"
    if body.note:
        region.notes = body.note

    db.flush()
    _rescore(db, page)

    audit.record(
        db, org_id=principal.org_id, action="review.correct", target_table="regions",
        target_id=region.id, actor_id=principal.id, actor_label=principal.label,
        before=before,
        after={
            "region": audit.snapshot(region, ["status", "confidence", "extracting_agent", "notes"]),
            "text": audit.snapshot(region.text_block, ["raw_text", "markdown"]) if region.text_block else {},
            "table": audit.snapshot(region.table, ["grid", "markdown"]) if region.table else {},
        },
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(region)
    return RegionOut.model_validate(region)


def _rescore(db: Session, page: Page) -> None:
    """Recompute page + document rollups after a human edit."""
    doc = db.query(Document).filter(Document.id == page.document_id).one()
    regions = page.regions
    done = [r for r in regions if r.status in (RegionStatus.EXTRACTED, RegionStatus.NEEDS_REVIEW)]

    page.confidence = round(sum(r.confidence for r in done) / len(done), 2) if done else 0.0
    if regions:
        failed = sum(1 for r in regions if r.status == RegionStatus.FAILED)
        # Human review cannot invent coverage that the sweep did not find, so we
        # only lift the page back toward its measured value by clearing failures.
        page.coverage_pct = round(100.0 * (1 - failed / len(regions)), 2) if failed else max(
            page.coverage_pct, 100.0 if not failed else page.coverage_pct
        )
    page.status = (
        RegionStatus.EXTRACTED
        if not any(r.status in (RegionStatus.NEEDS_REVIEW, RegionStatus.FAILED) for r in regions)
        else RegionStatus.NEEDS_REVIEW
    )
    db.flush()

    pages = db.query(Page).filter(Page.document_id == doc.id).all()
    if pages:
        doc.coverage_pct = round(sum(p.coverage_pct for p in pages) / len(pages), 2)
        doc.confidence = round(sum(p.confidence for p in pages) / len(pages), 2)

    outstanding = (
        db.query(Region)
        .join(Page, Region.page_id == Page.id)
        .filter(
            Page.document_id == doc.id,
            Region.status.in_([RegionStatus.NEEDS_REVIEW, RegionStatus.FAILED]),
        )
        .count()
    )
    if doc.status in (DocStatus.NEEDS_REVIEW, DocStatus.COMPLETE):
        doc.status = DocStatus.COMPLETE if outstanding == 0 else DocStatus.NEEDS_REVIEW
    db.flush()
