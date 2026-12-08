"""Agents 1-2: document classification and per-page profiling.

Page profiling is the single highest-leverage decision in the pipeline: it picks
the extraction route for every page that follows. Getting it wrong is expensive
in both directions -- routing a native page through OCR throws away a perfect
text layer and substitutes a lossy one; routing a scanned page through native
extraction silently returns almost nothing and the page looks "done".

So the classifier is deliberately conservative and evidence-based rather than
heuristic-by-vibes: it measures how much of the page's ink is reachable as text.
"""
from __future__ import annotations

from ..config import get_settings
from ..db.models import Document, DocStatus, Page, PageKind, RegionStatus
from .base import Agent, Context
from .geometry import area, normalise

settings = get_settings()

DOC_TYPE_SIGNALS = {
    "protocol": ["clinical trial protocol", "protocol number", "protocol no", "investigational plan",
                 "inclusion criteria", "exclusion criteria", "primary endpoint", "study design"],
    "sap": ["statistical analysis plan", "analysis populations", "sample size determination",
            "interim analysis", "multiplicity"],
    "ib": ["investigator's brochure", "investigator brochure", "nonclinical", "pharmacokinetics",
           "reference safety information"],
    "crf": ["case report form", "crf", "visit date", "subject initials", "site number"],
    "literature": ["abstract", "doi", "keywords", "references", "et al", "peer review"],
}


class DocumentClassifier(Agent):
    """Agent 1. Document type, source quality, whether OCR will be needed."""

    name = "DocumentClassifier"
    stage = "classification"

    async def run(self, ctx: Context) -> None:
        doc: Document = ctx.document
        pdf = ctx.pdf

        # Sample the front matter -- doc type lives in the first few pages.
        head = "\n".join(pdf[i].get_text() for i in range(min(6, pdf.page_count))).lower()

        scores = {
            t: sum(1 for kw in kws if kw in head) / len(kws)
            for t, kws in DOC_TYPE_SIGNALS.items()
        }
        best = max(scores, key=scores.get)
        doc_type, conf = (best, scores[best] * 100) if scores[best] > 0 else ("other", 0.0)

        # How much of the document is machine-readable at all?
        text_pages = sum(1 for p in pdf if len(p.get_text().strip()) > 60)
        text_ratio = text_pages / max(1, pdf.page_count)
        if text_ratio > 0.95:
            quality, ocr_required = "native_digital", False
        elif text_ratio < 0.10:
            quality, ocr_required = "scanned_raster", True
        else:
            quality, ocr_required = "hybrid_mixed", True

        # Escalate only when the deterministic signal is genuinely weak. A
        # confident keyword hit does not need a model.
        if ctx.llm.available and conf < 40 and head.strip():
            r = await ctx.llm.json(
                system=(
                    "You are a Document Classification Agent in a clinical document "
                    "intelligence pipeline. Reply with a single JSON object and nothing else."
                ),
                prompt=(
                    "Classify this document from its front matter.\n\n"
                    'Return: {"document_type": "protocol|sap|ib|crf|literature|other", '
                    '"confidence": 0-100, "reasoning": "one sentence"}\n\n'
                    f"FRONT MATTER:\n{head[:6000]}"
                ),
                max_tokens=300,
            )
            self.record_llm(ctx, r, None, self.name)
            if r.data and r.data.get("document_type"):
                doc_type = str(r.data["document_type"])
                conf = float(r.data.get("confidence", conf) or conf)

        doc.document_type = doc_type
        doc.source_quality = quality
        doc.doc_metadata = {
            **(doc.doc_metadata or {}),
            "classification": {
                "confidence": round(conf, 1),
                "text_page_ratio": round(text_ratio, 3),
                "ocr_required": ocr_required,
                "encrypted": pdf.is_encrypted,
                "has_outline": bool(pdf.get_toc()),
            },
        }
        doc.status = DocStatus.PROCESSING
        ctx.db.flush()


class PageProfiler(Agent):
    """Agent 2. Creates the Page rows and routes each one: native / scanned /
    hybrid / blank."""

    name = "PageProfiler"
    stage = "classification"

    async def run(self, ctx: Context) -> None:
        pdf = ctx.pdf
        for idx in range(pdf.page_count):
            pg = pdf[idx]
            w, h = pg.rect.width, pg.rect.height
            text = pg.get_text().strip()

            # Image coverage: what fraction of the page is occupied by raster
            # images? A scanned page is one big image; a native page with a logo
            # is not. Comparing coverage to a threshold rather than counting
            # images is what distinguishes those two cases.
            img_area = 0.0
            for img in pg.get_images(full=True):
                for r in pg.get_image_rects(img[0]):
                    img_area += area(normalise([r.x0, r.y0, r.x1, r.y1], w, h))
            img_area = min(1.0, img_area)

            drawings = len(pg.get_drawings())

            if not text and img_area < 0.02 and drawings < 3:
                kind = PageKind.BLANK
            elif img_area > 0.55 and len(text) < 100:
                # Page is mostly one big raster with no real text layer -> a scan.
                kind = PageKind.SCANNED
            elif img_area > 0.10 and len(text) > 100:
                kind = PageKind.HYBRID
            elif len(text) > 60:
                kind = PageKind.NATIVE
            else:
                # Little text, little image: could be a sparse cover page or a
                # vector-drawn diagram. Treat as hybrid so the visual agent looks.
                kind = PageKind.HYBRID if drawings > 8 else PageKind.SCANNED

            page = Page(
                page_number=idx + 1,
                kind=kind,
                width=w,
                height=h,
                rotation=pg.rotation,
                status=RegionStatus.PENDING,
                coverage_detail={
                    "image_area_ratio": round(img_area, 3),
                    "chars": len(text),
                    "vector_drawings": drawings,
                },
            )
            # Append through the relationship, not db.add(): the orchestrator has
            # already loaded document.pages, so a bare insert would leave that
            # collection stale and every downstream agent would iterate nothing.
            ctx.document.pages.append(page)
            ctx.db.flush()
            await ctx.emit_page(page)

        ctx.document.page_count = pdf.page_count
        ctx.db.flush()
