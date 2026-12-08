"""Agents 7-9: visual extraction, diagram interpretation, caption linking.

The difference between this and a PDF image dumper is that a figure leaves here
as *content*, not as a file path: a description that is searchable, the text
burned into it, and -- for flowcharts -- an actual node/edge graph. A CONSORT
diagram or a randomisation schema carries load-bearing trial logic that exists
nowhere else in the document; dropping it as `figure_3.png` silently loses it.
"""
from __future__ import annotations

import logging

from ..adapters.storage import doc_key, storage
from ..config import get_settings
from ..db.models import (
    Caption,
    Page,
    Region,
    RegionCategory,
    RegionKind,
    RegionStatus,
    VisualArtifact,
)
from .base import Agent, Context, gather_regions
from .geometry import area
from .layout import CAPTION_RE

log = logging.getLogger("pip.agents.visual")
settings = get_settings()


class VisualExtractor(Agent):
    """Agent 7. Crops figures/images, describes them, reads text inside them."""

    name = "VisualExtractor"
    stage = "images"

    async def run(self, ctx: Context) -> None:
        # Each figure is an independent vision-model call; run them concurrently (bounded) instead
        # of one-at-a-time so a document with many figures no longer serialises N slow HTTP calls.
        await gather_regions(
            self._process(ctx, page, region)
            for page in ctx.document.pages
            for region in page.regions
            if region.category == RegionCategory.VISUAL and region.status == RegionStatus.PENDING
        )

    async def _process(self, ctx: Context, page: Page, region: Region) -> None:
        await ctx.mark(region, page.page_number, RegionStatus.PROCESSING)
        try:
            await self._one(ctx, page, region)
        except Exception as e:
            log.warning("visual extract failed p%s: %s", page.page_number, e)
            await ctx.mark(
                region, page.page_number, RegionStatus.FAILED,
                confidence=0.0, notes=str(e)[:400],
            )

    async def _one(self, ctx: Context, page: Page, region: Region) -> None:
        png = ctx.crop(page.page_number, region.bbox)
        key = doc_key(
            ctx.document.org_id, ctx.document.id, "figures",
            f"p{page.page_number}_{str(region.id)[:8]}.png",
        )
        storage().put(key, png)

        from PIL import Image
        import io as _io

        with Image.open(_io.BytesIO(png)) as im:
            iw, ih = im.size

        art = VisualArtifact(region_id=region.id, storage_key=key, width=iw, height=ih)

        # A figure without a description is an unsearchable black box. This is
        # the one place we always spend an LLM call when a key exists.
        confidence = 60.0
        if ctx.llm.available:
            resp = await ctx.llm.json(
                system=(
                    "You are a Visual Extraction Agent for clinical and scientific documents. "
                    "Describe figures precisely and transcribe any text visible inside them. "
                    "Reply with one JSON object only."
                ),
                prompt=(
                    "Analyse this figure from a clinical document.\n\n"
                    'Return: {"figure_type": "chart|photograph|medical_image|schematic|logo|'
                    'screenshot|other", "description": "2-4 sentences: what it shows and what a '
                    'reader should take from it", "visible_text": "verbatim text inside the image, '
                    'or empty string", "is_flowchart": bool, "confidence": 0-100}\n\n'
                    "If it is a flowchart or process diagram, set is_flowchart true."
                ),
                images=[png],
                max_tokens=1200,
            )
            self.record_llm(ctx, resp, page.page_number, self.name)
            if resp.data:
                d = resp.data
                art.diagram_type = str(d.get("figure_type") or "other")
                art.description = str(d.get("description") or "")
                art.ocr_text = str(d.get("visible_text") or "")
                confidence = float(d.get("confidence", 85) or 85)
                region.escalated = True

                # A "figure" that is really a flowchart gets re-routed to the
                # diagram agent, which decomposes it into a graph.
                if d.get("is_flowchart"):
                    region.category = RegionCategory.DIAGRAM
                    region.kind = RegionKind.FLOWCHART
                    region.extracting_agent = "DiagramInterpreter"
                    ctx.db.add(art)
                    await ctx.mark(region, page.page_number, RegionStatus.PENDING,
                                   confidence=confidence)
                    return
        else:
            art.description = "(no LLM key configured: image stored, not described)"

        ctx.db.add(art)
        status = (
            RegionStatus.EXTRACTED
            if confidence >= settings.review_confidence_floor
            else RegionStatus.NEEDS_REVIEW
        )
        await ctx.mark(region, page.page_number, status, confidence=confidence)


class DiagramInterpreter(Agent):
    """Agent 8. Flowcharts / study schemas / CONSORT -> {nodes, edges}."""

    name = "DiagramInterpreter"
    stage = "diagrams"

    async def run(self, ctx: Context) -> None:
        # Each diagram is an independent vision-model call; run them concurrently (bounded).
        await gather_regions(
            self._process(ctx, page, region)
            for page in ctx.document.pages
            for region in page.regions
            if region.category == RegionCategory.DIAGRAM and region.status == RegionStatus.PENDING
        )

    async def _process(self, ctx: Context, page: Page, region: Region) -> None:
        await ctx.mark(region, page.page_number, RegionStatus.PROCESSING)

        png = ctx.crop(page.page_number, region.bbox, pad=0.02)
        key = doc_key(
            ctx.document.org_id, ctx.document.id, "diagrams",
            f"p{page.page_number}_{str(region.id)[:8]}.png",
        )
        storage().put(key, png)

        art = region.visual
        if art is None:
            from PIL import Image
            import io as _io

            with Image.open(_io.BytesIO(png)) as im:
                iw, ih = im.size
            art = VisualArtifact(region_id=region.id, storage_key=key, width=iw, height=ih)
            ctx.db.add(art)
        else:
            art.storage_key = key

        if not ctx.llm.available:
            # Without vision we can store the picture but not read it.
            # Say so, rather than reporting a diagram as extracted.
            art.description = "(no LLM key configured: diagram stored, not interpreted)"
            await ctx.mark(
                region, page.page_number, RegionStatus.NEEDS_REVIEW, confidence=40.0,
                notes="diagram requires vision model; none configured",
            )
            return

        resp = await ctx.llm.json(
            system=(
                "You are a Functional Diagram Interpreter for clinical trial documents. "
                "You convert flowcharts, CONSORT diagrams, study schemas, visit schedules "
                "and randomisation logic into an exact node/edge graph. Transcribe labels "
                "verbatim. Never invent a node or an edge that is not drawn. "
                "Reply with one JSON object only."
            ),
            prompt=(
                "Decompose this diagram.\n\n"
                'Return: {"diagram_type": "consort|study_design|visit_schedule|'
                'randomisation|dose_escalation|decision_tree|other", '
                '"description": "3-5 sentences describing the process end to end", '
                '"nodes": [{"id": "n1", "label": "Screening", "type": "start|process|'
                'decision|endpoint|terminal", "detail": "e.g. Day -14 to -1"}], '
                '"edges": [{"from": "n1", "to": "n2", "label": "eligible"}], '
                '"confidence": 0-100}'
            ),
            images=[png],
            max_tokens=4000,
        )
        self.record_llm(ctx, resp, page.page_number, self.name)

        if not resp.data or not resp.data.get("nodes"):
            await ctx.mark(
                region, page.page_number, RegionStatus.NEEDS_REVIEW, confidence=45.0,
                notes="vision model could not resolve a graph from this diagram",
            )
            return

        d = resp.data
        art.diagram_type = str(d.get("diagram_type") or "other")
        art.description = str(d.get("description") or "")
        art.graph = {"nodes": d.get("nodes") or [], "edges": d.get("edges") or []}
        region.escalated = True
        conf = float(d.get("confidence", 85) or 85)
        status = (
            RegionStatus.EXTRACTED
            if conf >= settings.review_confidence_floor
            else RegionStatus.NEEDS_REVIEW
        )
        await ctx.mark(region, page.page_number, status, confidence=conf)


class CaptionLinker(Agent):
    """Agent 9. Binds each caption to the figure or table it describes.

    Geometry first (a caption sits directly under or over its target), label
    agreement second ("Figure 8" near a figure beats "Figure 8" near a table).
    An unlinked caption is an orphan and gets flagged rather than silently
    dropped -- an orphan usually means the figure itself was missed.
    """

    name = "CaptionLinker"
    stage = "captions"

    async def run(self, ctx: Context) -> None:
        for page in ctx.document.pages:
            caps = [
                r for r in page.regions
                if r.category == RegionCategory.CAPTION and r.status == RegionStatus.PENDING
            ]
            if not caps:
                continue

            targets = [
                r for r in page.regions
                if r.category in (RegionCategory.VISUAL, RegionCategory.DIAGRAM)
                or r.kind == RegionKind.TABLE
            ]

            fpage = ctx.pdf[page.page_number - 1]
            import fitz

            for cap in caps:
                await ctx.mark(cap, page.page_number, RegionStatus.PROCESSING)

                x0, y0, x1, y1 = cap.bbox
                w, h = page.width, page.height
                text = fpage.get_textbox(fitz.Rect(x0 * w, y0 * h, x1 * w, y1 * h)).strip()

                m = CAPTION_RE.match(text)
                label = f"{m.group(1).title()} {m.group(2)}" if m else None
                wants_table = bool(m) and m.group(1).lower().startswith(("table", "tbl"))

                best, best_score = None, 0.0
                for t in targets:
                    tx0, ty0, tx1, ty1 = t.bbox
                    # Horizontal overlap: a caption is centred on its target.
                    ox = max(0.0, min(x1, tx1) - max(x0, tx0)) / max(1e-6, (x1 - x0))
                    if ox < 0.25:
                        continue
                    # Vertical gap, whichever side the caption sits on.
                    gap = ty0 - y1 if ty0 >= y1 else y0 - ty1
                    if gap < -0.02 or gap > 0.12:
                        continue

                    score = (1.0 - gap / 0.12) * 0.6 + ox * 0.25
                    is_table = t.kind == RegionKind.TABLE
                    if m and (is_table == wants_table):
                        score += 0.30  # the label agrees with what is actually there
                    elif m:
                        score -= 0.20
                    # Captions below figures, above tables -- the usual convention.
                    if (not is_table and ty1 <= y0) or (is_table and ty0 >= y1):
                        score += 0.08
                    if score > best_score:
                        best, best_score = t, score

                conf = round(min(99.0, best_score * 100), 1) if best else 0.0
                ctx.db.add(
                    Caption(
                        region_id=cap.id,
                        target_region_id=best.id if best else None,
                        label=label,
                        text=text,
                        link_confidence=conf,
                    )
                )
                if best is None:
                    await ctx.mark(
                        cap, page.page_number, RegionStatus.NEEDS_REVIEW, confidence=0.0,
                        notes="orphan caption: no figure or table found nearby",
                    )
                else:
                    status = (
                        RegionStatus.EXTRACTED if conf >= 50
                        else RegionStatus.NEEDS_REVIEW
                    )
                    await ctx.mark(cap, page.page_number, status, confidence=max(conf, 50.0))
