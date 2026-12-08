"""Agents 3 + 5: layout detection and reading order.

The blueprint called for Detectron2 / LayoutParser here. Those do not install on
Windows without a CUDA build chain, and more importantly they are the wrong tool
for a *native* PDF: a vision model re-detects, with error, structure the PDF file
already states exactly. So the detector is evidence-first:

  native/hybrid page -> read the real structure (text blocks, image rects, ruling
                        lines, vector paths) straight out of the PDF operators
  scanned page       -> fall back to pixels: raster the page and let OCR/VLM
                        segment it

This is both more accurate and ~100x cheaper on the pages that make up the bulk
of a clinical protocol. A vision layout model can be added later as a third
strategy behind the same interface without touching anything downstream.
"""
from __future__ import annotations

import io
import re

from ..db.models import Page, PageKind, Region, RegionCategory, RegionKind, RegionStatus
from .base import Agent, Context
from .geometry import area, contained, iou, merge_overlapping, normalise, reading_order

# "Figure 3.", "Table 12:", "Fig 2 -", "Exhibit A"
CAPTION_RE = re.compile(
    r"^\s*(figure|fig\.?|table|tbl\.?|exhibit|scheme|chart|appendix)\s*"
    r"([0-9]+(?:[.\-][0-9]+)*|[ivxlc]+|[A-Z])\s*[.:\-–—)]?\s",
    re.IGNORECASE,
)
HEADING_RE = re.compile(r"^\s*(\d+(\.\d+)*\.?)\s+\S")  # "3.1.2 Study Design"


class LayoutDetector(Agent):
    """Agent 3. Segments every page into typed, non-overlapping regions."""

    name = "LayoutDetector"
    stage = "layout"

    async def run(self, ctx: Context) -> None:
        import pdfplumber

        pages: list[Page] = list(ctx.document.pages)
        # pdfplumber is opened once for the whole document: its per-open cost is
        # significant and re-opening per page dominated the profile.
        raw = ctx.pdf.tobytes()
        with pdfplumber.open(io.BytesIO(raw)) as plumber:
            for page in pages:
                if page.kind == PageKind.BLANK:
                    page.status = RegionStatus.EXTRACTED
                    page.coverage_pct = 100.0
                    page.confidence = 100.0
                    page.coverage_detail = {**page.coverage_detail, "blank": True}
                    ctx.db.flush()
                    await ctx.emit_page(page)
                    continue

                page.status = RegionStatus.PROCESSING
                ctx.db.flush()
                await ctx.emit_page(page)

                regions = self._detect(ctx, page, plumber.pages[page.page_number - 1])
                # Append through page.regions so the in-session collection stays
                # authoritative; the cascade handles the insert.
                for r in regions:
                    page.regions.append(r)
                ctx.db.flush()
                for r in regions:
                    await ctx.emit_region(r, page.page_number)

    # ---------------------------------------------------------------- detect
    def _detect(self, ctx: Context, page: Page, pplumber) -> list[Region]:
        fpage = ctx.pdf[page.page_number - 1]
        w, h = page.width, page.height

        if page.kind == PageKind.SCANNED:
            # No usable text layer. Emit one whole-page region; the OCR agent
            # will segment it from pixels. Marking it as a single region keeps
            # the coverage contract honest -- we know we have not segmented it.
            return [
                Region(
                    page_id=page.id,
                    category=RegionCategory.TEXT_TABLE,
                    kind=RegionKind.UNKNOWN,
                    bbox=[0.0, 0.0, 1.0, 1.0],
                    reading_order=0,
                    status=RegionStatus.PENDING,
                    extracting_agent="OCRConsensus",
                    notes="scanned page: segmentation deferred to OCR",
                )
            ]

        candidates: list[tuple[list[float], RegionCategory, RegionKind, str]] = []

        # --- tables ------------------------------------------------------------
        # Ruled tables are trusted: ruling lines are unambiguous evidence.
        #
        # Borderless tables have to be found by text alignment, and that strategy
        # is aggressive -- justified prose has aligned left edges too, so it will
        # happily report a body paragraph as a 1-column "table". Left unchecked it
        # does real damage: the phantom table swallows the text blocks inside it
        # (they get skipped as "already covered"), so the page loses its actual
        # content and the table agent then fails to find a grid in a paragraph.
        #
        # So text-strategy candidates must *prove* they are tabular: extract the
        # grid and require genuine 2-D structure. Prose cannot pass this.
        table_boxes: list[list[float]] = []
        try:
            for t in pplumber.find_tables(
                table_settings={"vertical_strategy": "lines", "horizontal_strategy": "lines"}
            ):
                b = normalise(t.bbox, w, h)
                if area(b) <= 0.008 or any(iou(b, e) > 0.35 for e in table_boxes):
                    continue
                # A ruled box with only ONE column is not a table -- it is a
                # bordered paragraph, a callout, or a text frame (common in
                # protocols). Reading it as an "N x 1 table" turns prose into a
                # stack of one-cell rows. A real table needs >= 2 columns; the
                # single-column box is left for the text path to extract as prose.
                if _column_count(t) < 2:
                    continue
                table_boxes.append(b)
        except Exception:
            pass  # a malformed table graph must not cost us the page

        # Borderless tables are NOT detected here. pdfplumber's text-alignment
        # strategy was measured on real pages and is unreliable in both
        # directions: it reported justified prose as a 4-column table (swallowing
        # the page's actual paragraphs, which then extracted as nothing), and on
        # a page with a genuine borderless table it merged the table with the
        # surrounding prose into one 7-column blob. No density, rectangularity or
        # column-occupancy threshold separates those cases -- I measured them and
        # they overlap.
        #
        # Guessing wrong here is expensive: a phantom table silently destroys the
        # page's real text. So the borderless case is handed to TableIntelligence,
        # which recovers it from its caption ("Table 3. ...") using the vision
        # model -- a precise trigger instead of a page-wide guess.

        for b in merge_overlapping(table_boxes, 0.25):
            candidates.append((b, RegionCategory.TEXT_TABLE, RegionKind.TABLE, "TableIntelligence"))

        # --- raster images ----------------------------------------------------
        img_boxes: list[list[float]] = []
        for img in fpage.get_images(full=True):
            for r in fpage.get_image_rects(img[0]):
                b = normalise([r.x0, r.y0, r.x1, r.y1], w, h)
                if area(b) > 0.004:  # drop rules, bullets, 1px spacers
                    img_boxes.append(b)
        for b in merge_overlapping(img_boxes, 0.3):
            candidates.append((b, RegionCategory.VISUAL, RegionKind.FIGURE, "VisualExtractor"))

        # --- vector diagrams: clusters of drawing paths ------------------------
        # A CONSORT chart in a native PDF is not an image -- it is hundreds of
        # line/curve operators. Clustering them is the only way to see it at all.
        for b in self._vector_clusters(fpage, w, h):
            if any(iou(b, t) > 0.3 for t, *_ in candidates):
                continue
            candidates.append((b, RegionCategory.DIAGRAM, RegionKind.FLOWCHART, "DiagramInterpreter"))

        # --- text blocks -------------------------------------------------------
        blocks = fpage.get_text("dict").get("blocks", [])
        for blk in blocks:
            if blk.get("type") != 0:  # 0 = text
                continue
            b = normalise(blk["bbox"], w, h)
            if area(b) < 0.0004:
                continue
            # Text inside a table or stamped on a figure belongs to that region.
            if any(contained(b, other, 0.75) for other, *_ in candidates):
                continue

            text = "".join(
                sp.get("text", "") for ln in blk.get("lines", []) for sp in ln.get("spans", [])
            ).strip()
            if not text:
                continue

            kind, cat, agent = self._label(text, b, blk)
            candidates.append((b, cat, kind, agent))

        if not candidates:
            return []

        boxes = [c[0] for c in candidates]
        order = reading_order(boxes)
        rank = {idx: pos for pos, idx in enumerate(order)}

        return [
            Region(
                page_id=page.id,
                category=cat,
                kind=kind,
                bbox=b,
                reading_order=rank[i],
                status=RegionStatus.PENDING,
                extracting_agent=agent,
            )
            for i, (b, cat, kind, agent) in enumerate(candidates)
        ]

    # ------------------------------------------------------------------ label
    def _label(self, text: str, b: list[float], blk: dict):
        """Assign a layout kind to a text block from its content and position."""
        y0, y1 = b[1], b[3]

        if CAPTION_RE.match(text):
            return RegionKind.CAPTION, RegionCategory.CAPTION, "CaptionLinker"

        # Headers/footers: small type, pinned to the page margins.
        sizes = [sp.get("size", 10) for ln in blk.get("lines", []) for sp in ln.get("spans", [])]
        avg_size = sum(sizes) / len(sizes) if sizes else 10.0
        if y1 < 0.06 and avg_size < 11:
            return RegionKind.HEADER, RegionCategory.TEXT_TABLE, "TextExtractor"
        if y0 > 0.94 and avg_size < 11:
            return RegionKind.FOOTER, RegionCategory.TEXT_TABLE, "TextExtractor"

        # A dotted leader ("Introduction ....... 12") is the signature of a TOC
        # line, and TOC is its own category per the spec.
        if re.search(r"\.{4,}\s*\d+\s*$", text) or re.search(r"…{2,}", text):
            return RegionKind.TOC_ENTRY, RegionCategory.INDEX, "IndexExtractor"

        bold = any(
            (sp.get("flags", 0) & 2 ** 4)
            for ln in blk.get("lines", [])
            for sp in ln.get("spans", [])
        )
        if HEADING_RE.match(text) and len(text) < 200:
            return RegionKind.HEADING, RegionCategory.TEXT_TABLE, "TextExtractor"
        if (bold or avg_size > 13) and len(text) < 140:
            kind = RegionKind.TITLE if avg_size > 16 else RegionKind.HEADING
            return kind, RegionCategory.TEXT_TABLE, "TextExtractor"
        if re.match(r"^\s*([•●▪\-\*]|\(?[a-z0-9]{1,3}[.)])\s+", text):
            return RegionKind.LIST, RegionCategory.TEXT_TABLE, "TextExtractor"

        return RegionKind.PARAGRAPH, RegionCategory.TEXT_TABLE, "TextExtractor"

    # --------------------------------------------------------------- vectors
    def _vector_clusters(self, fpage, w: float, h: float) -> list[list[float]]:
        """Cluster vector drawing paths into candidate diagram regions.

        Single-link clustering over path bounding boxes with a proximity
        threshold. Long thin paths (table rules, underlines, page borders) are
        filtered out first, otherwise every ruled table reads as a flowchart.
        """
        paths = []
        for d in fpage.get_drawings():
            r = d["rect"]
            bw, bh = r.x1 - r.x0, r.y1 - r.y0
            if bw <= 0 or bh <= 0:
                continue
            aspect = max(bw, bh) / max(1e-6, min(bw, bh))
            if aspect > 25:  # a rule, not a shape
                continue
            if bw * bh < 40:  # noise
                continue
            paths.append([r.x0, r.y0, r.x1, r.y1])

        if len(paths) < 6:  # too few shapes to be a diagram
            return []

        GAP = 0.05 * max(w, h)
        clusters: list[list[list[float]]] = []
        for p in paths:
            for c in clusters:
                if any(
                    not (p[2] + GAP < q[0] or q[2] + GAP < p[0]
                         or p[3] + GAP < q[1] or q[3] + GAP < p[1])
                    for q in c
                ):
                    c.append(p)
                    break
            else:
                clusters.append([p])

        # Merge clusters that ended up adjacent (single-link is order-dependent).
        merged, changed = clusters, True
        while changed:
            changed = False
            for i in range(len(merged)):
                for j in range(i + 1, len(merged)):
                    bi = _bounds(merged[i])
                    bj = _bounds(merged[j])
                    if not (bi[2] + GAP < bj[0] or bj[2] + GAP < bi[0]
                            or bi[3] + GAP < bj[1] or bj[3] + GAP < bi[1]):
                        merged[i] += merged[j]
                        merged.pop(j)
                        changed = True
                        break
                if changed:
                    break

        out = []
        for c in merged:
            if len(c) < 6:
                continue
            b = normalise(_bounds(c), w, h)
            if area(b) > 0.02:  # a real diagram occupies real space
                out.append(b)
        return out


def _bounds(paths: list[list[float]]) -> list[float]:
    return [
        min(p[0] for p in paths),
        min(p[1] for p in paths),
        max(p[2] for p in paths),
        max(p[3] for p in paths),
    ]


def _column_count(table) -> int:
    """How many columns a pdfplumber ruled table actually has.

    The extracted grid width is the reliable signal: pdfplumber pads every row to
    the true column count, so the widest row IS the column count -- 1 for a
    bordered paragraph, >=2 for a real table. (Its `.columns` attribute is the
    column count too, used only as a fallback.) Used to reject single-column
    "tables", which are bordered text blocks, not tabular data.
    """
    try:
        grid = table.extract()
        n = max((len(r) for r in grid if r), default=0)
        if n:
            return n
    except Exception:
        pass
    try:
        cols = getattr(table, "columns", None)
        return len(cols) if cols else 0
    except Exception:
        return 0
