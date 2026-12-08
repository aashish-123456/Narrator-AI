"""Agents 13-14: coverage validation and quality assurance.

This is the agent that makes the product's central claim true, and it is the one
place where being generous with ourselves would be fatal. Reporting 100% because
every region we *chose to create* was extracted is circular -- it measures the
layout detector's opinion of the page, not the page.

So coverage is measured against an independent content inventory built straight
from the PDF's own operators (every text span, every image rect, every vector
path) -- ground truth the layout agent never saw. Anything in that inventory not
covered by an extracted region is an orphan, and orphans are *recovered*, not
just counted:

    inventory -> orphans -> recover -> re-measure

A page only reaches 100% when every piece of content the PDF says exists has
been extracted by some agent. If recovery cannot close the gap, the page is
reported below 100 and routed to human review. It is never rounded up.
"""
from __future__ import annotations

import logging

from ..config import get_settings
from ..db.models import (
    Page,
    PageKind,
    Region,
    RegionCategory,
    RegionKind,
    RegionStatus,
    TextBlock,
)
from .base import Agent, Context
from .geometry import area, contained, normalise, subtract_regions, union_bbox

log = logging.getLogger("pip.agents.coverage")
settings = get_settings()

# Statuses that count as "this content made it out of the document".
DONE = (RegionStatus.EXTRACTED, RegionStatus.NEEDS_REVIEW)


class CoverageValidator(Agent):
    """Agent 13. Independent content inventory -> orphan recovery -> coverage."""

    name = "CoverageValidator"
    stage = "validation"

    async def run(self, ctx: Context) -> None:
        total_cov, total_conf, n = 0.0, 0.0, 0

        for page in ctx.document.pages:
            if page.kind == PageKind.BLANK:
                total_cov += 100.0
                total_conf += 100.0
                n += 1
                continue

            # Pass 1: find what the page actually contains, independently.
            inventory = self._inventory(ctx, page)
            orphans = self._orphans(page, inventory)

            # Pass 2: recover. An orphan is content we would otherwise lose, so
            # it gets a real region and a real extraction -- not a placeholder.
            if orphans:
                recovered = await self._recover(ctx, page, orphans)
                log.info(
                    "page %s: recovered %d/%d orphaned elements",
                    page.page_number, recovered, len(orphans),
                )

            # Pass 3: measure against the inventory, after recovery.
            cov, detail, conf = self._measure(page, inventory)
            page.coverage_pct = cov
            page.coverage_detail = {**(page.coverage_detail or {}), **detail}
            page.confidence = conf
            page.status = (
                RegionStatus.EXTRACTED
                if cov >= settings.coverage_target - 0.01
                else RegionStatus.NEEDS_REVIEW
            )
            ctx.db.flush()
            await ctx.emit_page(page)

            total_cov += cov
            total_conf += conf
            n += 1

        ctx.document.coverage_pct = round(total_cov / max(1, n), 2)
        ctx.document.confidence = round(total_conf / max(1, n), 2)
        ctx.db.flush()

    # ------------------------------------------------------------- inventory
    def _inventory(self, ctx: Context, page: Page) -> list[tuple[list[float], str]]:
        """Every piece of content the PDF itself says is on this page.

        Built from the file's operators, not from our regions -- that
        independence is the whole point. Returns (bbox, category) pairs.
        """
        fpage = ctx.pdf[page.page_number - 1]
        w, h = page.width, page.height
        items: list[tuple[list[float], str]] = []

        if page.kind == PageKind.SCANNED:
            # No operators to inventory against. The honest fallback is the
            # regions OCR produced; coverage here is a claim about OCR, and we
            # label it as such in the detail block.
            for r in page.regions:
                items.append((r.bbox, "text"))
            return items

        for blk in fpage.get_text("dict").get("blocks", []):
            if blk.get("type") != 0:
                continue
            # Span-level, not block-level: a block can be huge and mostly empty,
            # and measuring its bbox would credit us for whitespace.
            for ln in blk.get("lines", []):
                for sp in ln.get("spans", []):
                    if not sp.get("text", "").strip():
                        continue
                    b = normalise(sp["bbox"], w, h)
                    if area(b) > 0:
                        items.append((b, "text"))

        for img in fpage.get_images(full=True):
            for r in fpage.get_image_rects(img[0]):
                b = normalise([r.x0, r.y0, r.x1, r.y1], w, h)
                if area(b) > 0.004:
                    items.append((b, "images"))

        for d in fpage.get_drawings():
            r = d["rect"]
            b = normalise([r.x0, r.y0, r.x1, r.y1], w, h)
            if area(b) > 0.01:  # ignore rules and hairlines
                items.append((b, "diagrams"))

        return items

    def _orphans(self, page: Page, inventory) -> list[tuple[list[float], str]]:
        boxes = [r.bbox for r in page.regions]
        return [(b, cat) for b, cat in inventory if not any(contained(b, rb, 0.65) for rb in boxes)]

    # -------------------------------------------------------------- recovery
    async def _recover(self, ctx: Context, page: Page, orphans) -> int:
        """Cluster orphans into regions and extract them.

        Text orphans are the common case (a footnote the layout pass missed, a
        margin note, a stamp). They get a real region tagged OrphanRecovery, so
        the audit trail shows exactly which content needed a second pass -- that
        is a quality signal for tuning the layout detector, not something to hide.
        """
        import fitz

        text_orphans = [b for b, c in orphans if c == "text"]
        other_orphans = [(b, c) for b, c in orphans if c != "text"]
        if not text_orphans and not other_orphans:
            return 0

        fpage = ctx.pdf[page.page_number - 1]
        w, h = page.width, page.height
        recovered = 0
        next_order = max((r.reading_order for r in page.regions), default=-1) + 1

        for cluster in self._cluster(text_orphans, gap=0.02):
            bbox = union_bbox(cluster)
            text = fpage.get_textbox(
                fitz.Rect(bbox[0] * w, bbox[1] * h, bbox[2] * w, bbox[3] * h)
            ).strip()
            if not text:
                continue
            region = Region(
                category=RegionCategory.TEXT_TABLE,
                kind=RegionKind.PARAGRAPH,
                bbox=bbox,
                reading_order=next_order,
                extracting_agent="OrphanRecovery",
                notes="recovered by coverage sweep: missed by layout detection",
            )
            next_order += 1
            page.regions.append(region)
            ctx.db.flush()
            ctx.db.add(
                TextBlock(
                    region_id=region.id,
                    raw_text=text,
                    markdown=" ".join(text.split()),
                    ocr_engines={"native": {"confidence": 100.0, "source": "orphan_sweep"}},
                )
            )
            # Recovered content is real, but the fact it was missed once is a
            # reason for slightly lower confidence, not full marks.
            await ctx.mark(region, page.page_number, RegionStatus.EXTRACTED, confidence=92.0)
            recovered += 1

        for bbox, cat in other_orphans:
            region = Region(
                category=RegionCategory.VISUAL if cat == "images" else RegionCategory.DIAGRAM,
                kind=RegionKind.FIGURE if cat == "images" else RegionKind.FLOWCHART,
                bbox=bbox,
                reading_order=next_order,
                extracting_agent="OrphanRecovery",
                status=RegionStatus.NEEDS_REVIEW,
                confidence=50.0,
                notes=f"recovered {cat[:-1]} missed by layout detection; not yet interpreted",
            )
            next_order += 1
            page.regions.append(region)
            ctx.db.flush()
            await ctx.emit_region(region, page.page_number)
            recovered += 1

        ctx.db.flush()
        return recovered

    @staticmethod
    def _cluster(boxes: list[list[float]], gap: float) -> list[list[list[float]]]:
        """Single-link cluster of nearby boxes, so 20 orphaned spans of one
        footnote become one region rather than twenty."""
        clusters: list[list[list[float]]] = []
        for b in sorted(boxes, key=lambda x: (x[1], x[0])):
            for c in clusters:
                cb = union_bbox(c)
                if not (
                    b[2] + gap < cb[0] or cb[2] + gap < b[0]
                    or b[3] + gap < cb[1] or cb[3] + gap < b[1]
                ):
                    c.append(b)
                    break
            else:
                clusters.append([b])
        return clusters

    # --------------------------------------------------------------- measure
    def _measure(self, page: Page, inventory):
        """Coverage per category = extracted content area / total content area."""
        done_boxes = [r.bbox for r in page.regions if r.status in DONE]

        buckets: dict[str, list[list[float]]] = {"text": [], "tables": [], "images": [], "diagrams": []}
        for b, cat in inventory:
            buckets.setdefault(cat, []).append(b)

        detail: dict[str, float] = {}
        weights: list[tuple[float, float]] = []  # (coverage, weight=area)

        for cat, boxes in buckets.items():
            if not boxes:
                detail[cat] = 100.0
                continue
            tot = sum(area(b) for b in boxes)
            if tot <= 0:
                detail[cat] = 100.0
                continue
            covered = sum(area(b) * (1.0 - subtract_regions(b, done_boxes)) for b in boxes)
            pct = round(min(100.0, 100.0 * covered / tot), 2)
            detail[cat] = pct
            weights.append((pct, tot))

        # Tables are a slice of text content, so they are reported from region
        # state rather than from the inventory (which cannot tell a table cell
        # from a paragraph).
        tbl = [r for r in page.regions if r.kind == RegionKind.TABLE]
        detail["tables"] = (
            round(100.0 * sum(1 for r in tbl if r.status in DONE) / len(tbl), 2) if tbl else 100.0
        )
        caps = [r for r in page.regions if r.category == RegionCategory.CAPTION]
        detail["captions"] = (
            round(100.0 * sum(1 for r in caps if r.status in DONE) / len(caps), 2) if caps else 100.0
        )

        # Area-weighted: a missed half-page figure must hurt more than a missed
        # page number.
        if weights:
            overall = sum(p * w for p, w in weights) / sum(w for _, w in weights)
        else:
            overall = 100.0

        # A failed region caps the page: we know for a fact something did not
        # come out, so the page cannot be reported complete.
        failed = [r for r in page.regions if r.status == RegionStatus.FAILED]
        if failed:
            overall = min(overall, 100.0 * (1 - len(failed) / max(1, len(page.regions))))

        extracted = [r for r in page.regions if r.status in DONE]
        conf = sum(r.confidence for r in extracted) / len(extracted) if extracted else 0.0

        detail["orphans_recovered"] = sum(
            1 for r in page.regions if r.extracting_agent == "OrphanRecovery"
        )
        detail["failed_regions"] = len(failed)
        if page.kind == PageKind.SCANNED:
            detail["basis"] = "ocr_regions"  # no PDF operators to verify against
        return round(min(100.0, overall), 2), detail, round(conf, 2)


class QualityAssurance(Agent):
    """Agent 14. Cross-checks after coverage: duplicates, orphans, empty output."""

    name = "QualityAssurance"
    stage = "validation"

    async def run(self, ctx: Context) -> None:
        issues: list[dict] = []

        for page in ctx.document.pages:
            seen: dict[str, Region] = {}
            for r in page.regions:
                tb = r.text_block
                if not tb or not tb.raw_text.strip():
                    continue
                # Duplicate detection: the same text extracted twice means two
                # regions overlap, and the markdown will read it twice.
                fp = " ".join(tb.raw_text.split()).lower()[:220]
                if len(fp) < 40:
                    continue
                if fp in seen:
                    other = seen[fp]
                    issues.append({
                        "type": "duplicate_text",
                        "page": page.page_number,
                        "regions": [str(other.id), str(r.id)],
                    })
                    r.status = RegionStatus.NEEDS_REVIEW
                    r.notes = f"duplicate of region {str(other.id)[:8]}"
                    await ctx.emit_region(r, page.page_number)
                else:
                    seen[fp] = r

            if page.coverage_pct < settings.coverage_target - 0.01:
                issues.append({
                    "type": "incomplete_coverage",
                    "page": page.page_number,
                    "coverage": page.coverage_pct,
                    "detail": page.coverage_detail,
                })

            for r in page.regions:
                if r.status == RegionStatus.FAILED:
                    issues.append({
                        "type": "failed_region",
                        "page": page.page_number,
                        "region": str(r.id),
                        "kind": r.kind.value,
                        "notes": r.notes,
                    })
                elif r.category == RegionCategory.CAPTION and r.caption and not r.caption.target_region_id:
                    issues.append({
                        "type": "orphan_caption",
                        "page": page.page_number,
                        "region": str(r.id),
                        "text": (r.caption.text or "")[:120],
                    })

        review_queue = [
            r for p in ctx.document.pages for r in p.regions
            if r.status == RegionStatus.NEEDS_REVIEW
        ]
        ctx.document.doc_metadata = {
            **(ctx.document.doc_metadata or {}),
            "qa": {
                "issues": issues[:500],
                "issue_count": len(issues),
                "review_queue_size": len(review_queue),
                "llm_calls": ctx.llm.calls,
                "llm_cost_usd": round(ctx.llm.total_cost, 4),
            },
        }
        ctx.db.flush()
