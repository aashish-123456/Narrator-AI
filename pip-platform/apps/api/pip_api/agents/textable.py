"""Agents 4 + 6: text (native + OCR consensus) and table intelligence.

Text and tables are one extraction category per the product spec, so they live
together and share a page pass.

On OCR consensus: the blueprint specified Surya + PaddleOCR + EasyOCR voting.
Those are multi-gigabyte torch installs that will not run on this machine, so the
engine set is discovered at runtime and consensus adapts to whoever shows up:

  * 2+ engines  -> real agreement voting; disagreement lowers confidence and
                   routes the region to human review
  * 1 engine    -> that engine's own confidence, no voting claim made
  * 0 engines   -> VLM transcription (Claude/GPT vision), which is what actually
                   happens on this box today

The point of consensus is not the specific engines. It is that a *disagreement
signal exists at all*, so a wrong character can be caught rather than shipped at
99% confidence. Adding Surya later is registering one more engine in `_engines()`.
"""
from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass

from ..config import get_settings
from ..db.models import (
    Page,
    PageKind,
    Region,
    RegionCategory,
    RegionKind,
    RegionStatus,
    TableArtifact,
    TextBlock,
)
from .base import Agent, Context, gather_regions
from .geometry import area, normalise, reading_order

log = logging.getLogger("pip.agents.textable")
settings = get_settings()


@dataclass
class OCRResult:
    engine: str
    text: str
    confidence: float


def _tesseract():
    """Return pytesseract if both the python binding and the binary are present."""
    try:
        import pytesseract
        from PIL import Image  # noqa: F401

        pytesseract.get_tesseract_version()  # raises if the exe is missing
        return pytesseract
    except Exception:
        return None


def _similarity(a: str, b: str) -> float:
    from difflib import SequenceMatcher

    return SequenceMatcher(None, a or "", b or "").ratio()


class TextExtractor(Agent):
    """Agent 4a. Native text layer -> markdown, preserving structure.

    For a native PDF this is lossless and free: the glyphs and their order are
    already in the file. Nothing a vision model produces can beat reading them.
    """

    name = "TextExtractor"
    stage = "text"

    async def run(self, ctx: Context) -> None:
        import fitz
        import math

        for page in ctx.document.pages:
            if page.kind in (PageKind.BLANK, PageKind.SCANNED):
                continue
            fpage = ctx.pdf[page.page_number - 1]
            w, h = page.width, page.height

            targets = [
                r for r in page.regions
                if r.extracting_agent == self.name and r.status == RegionStatus.PENDING
            ]
            for region in targets:
                await ctx.mark(region, page.page_number, RegionStatus.PROCESSING)

                x0, y0, x1, y1 = region.bbox
                rect = fitz.Rect(x0 * w, y0 * h, x1 * w, y1 * h)
                # Guard PyMuPDF: an inverted/degenerate/non-finite or out-of-page rect can crash
                # mupdf natively (access violation in JM_rects_overlap). Order the corners, clip to
                # the page, and skip the region if nothing valid remains instead of calling into C
                # with a bad rect. The get_textbox call is also wrapped so a residual native error
                # downgrades the one region to review rather than aborting the whole extraction.
                try:
                    rect.normalize()
                    rect &= fpage.rect
                except Exception:
                    rect = fitz.Rect()
                coords = (rect.x0, rect.y0, rect.x1, rect.y1)
                if rect.is_empty or rect.is_infinite or not all(map(math.isfinite, coords)):
                    await ctx.mark(
                        region, page.page_number, RegionStatus.NEEDS_REVIEW,
                        confidence=0.0, notes="invalid text-region bbox (skipped to avoid PDF crash)",
                    )
                    continue
                try:
                    raw = fpage.get_textbox(rect).strip()
                except Exception as _tx_exc:
                    await ctx.mark(
                        region, page.page_number, RegionStatus.NEEDS_REVIEW,
                        confidence=0.0, notes=f"text extraction failed: {type(_tx_exc).__name__}",
                    )
                    continue

                if not raw:
                    # A region with no reachable text is not a success. Either
                    # the layout box is wrong or the "text" is really an image.
                    await ctx.mark(
                        region, page.page_number, RegionStatus.NEEDS_REVIEW,
                        confidence=0.0, notes="empty text layer in a region labelled text",
                    )
                    continue

                md = self._to_markdown(raw, region.kind)
                ctx.db.add(
                    TextBlock(
                        region_id=region.id,
                        raw_text=raw,
                        markdown=md,
                        ocr_engines={"native": {"confidence": 100.0, "source": "pdf_text_layer"}},
                    )
                )
                await ctx.mark(region, page.page_number, RegionStatus.EXTRACTED, confidence=99.5)

    @staticmethod
    def _to_markdown(text: str, kind: RegionKind) -> str:
        text = re.sub(r"[ \t]+", " ", text).strip()
        # PDFs hyphenate across line breaks; rejoin before anything reads this.
        text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)

        if kind == RegionKind.TITLE:
            return f"# {text.replace(chr(10), ' ')}"
        if kind == RegionKind.HEADING:
            m = re.match(r"^\s*(\d+(?:\.\d+)*)", text)
            depth = min(6, 1 + m.group(1).count(".") + 1) if m else 2
            return f"{'#' * depth} {text.replace(chr(10), ' ')}"
        if kind == RegionKind.LIST:
            return "\n".join(
                f"- {re.sub(r'^\s*([•●▪\-\*]|\(?[a-z0-9]{1,3}[.)])\s*', '', ln).strip()}"
                for ln in text.split("\n") if ln.strip()
            )
        if kind in (RegionKind.FOOTNOTE, RegionKind.HEADER, RegionKind.FOOTER):
            return f"<!-- {kind.value}: {text.replace(chr(10), ' ')} -->"
        # Paragraph: unwrap the PDF's hard line breaks, keep blank-line breaks.
        return re.sub(r"(?<![.!?:;])\n(?!\n)", " ", text)


class OCRConsensus(Agent):
    """Agent 4b. Scanned pages: multi-engine transcription + agreement voting."""

    name = "OCRConsensus"
    stage = "ocr"

    def _engines(self):
        eng = []
        if (t := _tesseract()) is not None:
            eng.append(("tesseract", t))
        # Register Surya / PaddleOCR here when the target host can run torch.
        return eng

    async def run(self, ctx: Context) -> None:
        pages = [p for p in ctx.document.pages if p.kind == PageKind.SCANNED]
        if not pages:
            return

        engines = self._engines()
        for page in pages:
            placeholders = [
                r for r in page.regions
                if r.extracting_agent == self.name and r.status == RegionStatus.PENDING
            ]
            for r in placeholders:
                await ctx.mark(r, page.page_number, RegionStatus.PROCESSING)

            png = ctx.raster(page.page_number)
            results: list[OCRResult] = []
            word_boxes: list[tuple[list[float], str]] = []

            for eng_name, mod in engines:
                try:
                    txt, conf, boxes = self._run_tesseract(mod, png)
                    results.append(OCRResult(eng_name, txt, conf))
                    word_boxes = boxes or word_boxes
                except Exception as e:
                    log.warning("OCR engine %s failed on page %s: %s", eng_name, page.page_number, e)

            vlm_md = None
            # Always attempt a vision-LLM transcription when an LLM is available.
            # Previously we only escalated when local engines were missing or
            # disagreed; calling both (local OCR + VLM) lets us vote between
            # outputs and pick the most reliable transcript.
            if ctx.llm.available:
                resp = await ctx.llm.json(
                    system=(
                        "You are an OCR Consensus Agent for clinical documents. Transcribe the "
                        "page image completely and faithfully. Do not summarise, do not omit "
                        "headers, footers, page numbers or footnotes. Reply with one JSON object."
                    ),
                    prompt=(
                        "Transcribe this scanned page to Markdown, preserving reading order, "
                        "headings, lists and tables (tables as GitHub Markdown tables).\n\n"
                        'Return: {"markdown": "...", "confidence": 0-100, '
                        '"has_tables": bool, "has_figures": bool}'
                    ),
                    images=[png],
                    max_tokens=8000,
                )
                self.record_llm(ctx, resp, page.page_number, self.name)
                # Prefer structured JSON {markdown: ..., confidence: ...} when present.
                if resp.data and resp.data.get("markdown"):
                    vlm_md = str(resp.data["markdown"])
                    results.append(
                        OCRResult("vlm", vlm_md, float(resp.data.get("confidence", 90) or 90))
                    )
                # Fallback: some models return plain Markdown text rather than
                # a JSON object; accept that as a valid transcript.
                elif isinstance(resp.text, str) and resp.text.strip():
                    vlm_md = resp.text.strip()
                    results.append(OCRResult("vlm", vlm_md, 85.0))

            if not results:
                for r in placeholders:
                    await ctx.mark(
                        r, page.page_number, RegionStatus.FAILED, confidence=0.0,
                        notes="scanned page and no OCR engine or LLM key available",
                    )
                continue

            best = max(results, key=lambda r: r.confidence)
            agreement = (
                _similarity(results[0].text, results[1].text) * 100 if len(results) >= 2 else None
            )
            # Voting: agreement between independent engines is evidence; a single
            # engine's self-reported confidence is only a claim. Penalise
            # disagreement rather than trusting the more confident engine.
            confidence = best.confidence
            if agreement is not None:
                confidence = min(best.confidence, 60 + 0.4 * agreement)

            engine_audit = {
                r.engine: {"confidence": round(r.confidence, 1), "chars": len(r.text)}
                for r in results
            }
            if agreement is not None:
                engine_audit["_agreement_pct"] = round(agreement, 1)

            # Replace the whole-page placeholder with real regions, so the page
            # gets genuine per-region highlighting instead of one big rectangle.
            regions = self._segment(ctx, page, word_boxes, best, vlm_md)
            for r in placeholders:
                page.regions.remove(r)  # delete-orphan cascade removes the row
            ctx.db.flush()

            for reg, text in regions:
                page.regions.append(reg)
                ctx.db.flush()
                ctx.db.add(
                    TextBlock(
                        region_id=reg.id,
                        raw_text=text,
                        markdown=text,
                        ocr_engines=engine_audit,
                    )
                )
                status = (
                    RegionStatus.EXTRACTED
                    if confidence >= settings.review_confidence_floor
                    else RegionStatus.NEEDS_REVIEW
                )
                reg.escalated = vlm_md is not None
                await ctx.mark(reg, page.page_number, status, confidence=confidence)

    # ------------------------------------------------------------------ impl
    def _run_tesseract(self, pyt, png: bytes):
        from PIL import Image

        img = Image.open(io.BytesIO(png))
        data = pyt.image_to_data(img, output_type=pyt.Output.DICT)
        W, H = img.size

        words, confs, boxes = [], [], []
        for i, txt in enumerate(data["text"]):
            c = float(data["conf"][i])
            if not txt.strip() or c < 0:
                continue
            words.append(txt)
            confs.append(c)
            boxes.append(
                (
                    normalise(
                        [
                            data["left"][i],
                            data["top"][i],
                            data["left"][i] + data["width"][i],
                            data["top"][i] + data["height"][i],
                        ],
                        W,
                        H,
                    ),
                    txt,
                )
            )
        text = pyt.image_to_string(img).strip()
        conf = sum(confs) / len(confs) if confs else 0.0
        return text, conf, boxes

    def _segment(self, ctx: Context, page: Page, word_boxes, best: OCRResult, vlm_md: str | None):
        """Turn an OCR pass into regions.

        With word boxes (tesseract) we cluster into paragraphs and keep real
        geometry. Without them (VLM-only) we cannot know where the text sat, so
        we emit one honest full-page region rather than fabricating bboxes --
        inventing coordinates would corrupt the provenance guarantee that the
        whole product rests on.
        """
        if not word_boxes:
            md = vlm_md or best.text
            return [
                (
                    Region(
                        page_id=page.id,
                        category=RegionCategory.TEXT_TABLE,
                        kind=RegionKind.PARAGRAPH,
                        bbox=[0.0, 0.0, 1.0, 1.0],
                        reading_order=0,
                        extracting_agent=self.name,
                        notes="full-page OCR: no word geometry available from this engine",
                    ),
                    md,
                )
            ]

        # Group words into lines by vertical band, then lines into paragraphs by
        # vertical gap.
        lines: list[list[tuple[list[float], str]]] = []
        for b, t in sorted(word_boxes, key=lambda x: (round(x[0][1], 3), x[0][0])):
            for ln in lines:
                if abs(ln[0][0][1] - b[1]) < 0.008:
                    ln.append((b, t))
                    break
            else:
                lines.append([(b, t)])

        paras: list[list[list[tuple[list[float], str]]]] = []
        for ln in lines:
            if paras:
                prev = paras[-1][-1]
                gap = ln[0][0][1] - max(x[0][3] for x in prev)
                line_h = max(0.006, prev[0][0][3] - prev[0][0][1])
                if gap < line_h * 1.6:
                    paras[-1].append(ln)
                    continue
            paras.append([ln])

        out = []
        boxes = []
        for p in paras:
            words = [wb for ln in p for wb in ln]
            bx = [
                min(w[0][0] for w in words),
                min(w[0][1] for w in words),
                max(w[0][2] for w in words),
                max(w[0][3] for w in words),
            ]
            text = "\n".join(" ".join(t for _, t in ln) for ln in p)
            if text.strip():
                boxes.append(bx)
                out.append((bx, text))

        order = reading_order([b for b, _ in out])
        rank = {i: pos for pos, i in enumerate(order)}
        return [
            (
                Region(
                    page_id=page.id,
                    category=RegionCategory.TEXT_TABLE,
                    kind=RegionKind.PARAGRAPH,
                    bbox=bx,
                    reading_order=rank[i],
                    extracting_agent=self.name,
                ),
                text,
            )
            for i, (bx, text) in enumerate(out)
        ]


class TableIntelligence(Agent):
    """Agent 6. Tables -> markdown / CSV / HTML / JSON grid, with multi-page stitching."""

    name = "TableIntelligence"
    stage = "tables"

    async def run(self, ctx: Context) -> None:
        import pdfplumber

        raw = ctx.pdf.tobytes()
        extracted: list[tuple[Region, TableArtifact, int]] = []

        with pdfplumber.open(io.BytesIO(raw)) as plumber:
            tasks = []
            for page in ctx.document.pages:
                targets = [
                    r for r in page.regions
                    if r.kind == RegionKind.TABLE and r.status == RegionStatus.PENDING
                ]
                if not targets:
                    continue
                pp = plumber.pages[page.page_number - 1]
                for region in targets:
                    tasks.append(self._process_table(ctx, page, region, pp, extracted))
            # Independent per-table extraction; the slow part (vision escalation for a hard table)
            # runs concurrently. pdfplumber work is synchronous and completes atomically between
            # awaits, so sharing the page object across tasks on the single loop is safe.
            await gather_regions(tasks)

        # Keep multi-page stitching deterministic regardless of completion order.
        extracted.sort(key=lambda t: (t[2], t[0].reading_order))
        await self._recover_borderless(ctx, extracted)
        self._stitch(ctx, extracted)

    async def _process_table(self, ctx: Context, page: Page, region: Region, pp, extracted) -> None:
        await ctx.mark(region, page.page_number, RegionStatus.PROCESSING)
        art, conf = await self._extract(ctx, page, region, pp)
        if art is None:
            await ctx.mark(
                region, page.page_number, RegionStatus.NEEDS_REVIEW,
                confidence=0.0, notes="table detected but no cell grid recovered",
            )
            return
        ctx.db.add(art)
        ctx.db.flush()
        status = (
            RegionStatus.EXTRACTED
            if conf >= settings.review_confidence_floor
            else RegionStatus.NEEDS_REVIEW
        )
        await ctx.mark(region, page.page_number, status, confidence=conf)
        extracted.append((region, art, page.page_number))

    # ----------------------------------------------------- borderless tables
    async def _recover_borderless(self, ctx: Context, extracted: list) -> None:
        """Find tables that have no ruling lines, using their caption as the cue.

        Layout detection deliberately does not guess at borderless tables from
        text alignment -- measured on real pages, that produces phantom tables on
        ordinary prose and destroys the page's actual text.

        A caption is a far more reliable trigger. If a page says "Table 3." and no
        ruled table was found beneath it, then a borderless table is almost
        certainly there, and we know roughly where: between the caption and
        whatever comes next. That bounded crop goes to the vision model, which is
        good at exactly this and terrible at nothing else we need here.

        Cost is proportional to captions, not pages, so this stays cheap.
        """
        if not ctx.llm.available:
            return

        import fitz

        from .layout import CAPTION_RE

        tasks = []
        for page in ctx.document.pages:
            # CaptionLinker runs *after* this agent (it needs tables to link to),
            # so the Caption rows do not exist yet. Read the caption text straight
            # off the page instead of depending on an agent that has not run.
            fpage = ctx.pdf[page.page_number - 1]
            w, h = page.width, page.height
            captions = []
            for r in page.regions:
                if r.category != RegionCategory.CAPTION:
                    continue
                x0, y0, x1, y1 = r.bbox
                txt = fpage.get_textbox(fitz.Rect(x0 * w, y0 * h, x1 * w, y1 * h)).strip()
                m = CAPTION_RE.match(txt)
                if m and m.group(1).lower().startswith(("table", "tbl")):
                    captions.append(r)

            if not captions:
                continue

            existing = [r for r in page.regions if r.kind == RegionKind.TABLE]
            for cap in captions:
                tasks.append(self._recover_one(ctx, page, cap, existing, extracted))

        # Each borderless-table recovery is an independent vision call; run them concurrently.
        await gather_regions(tasks)

    async def _recover_one(self, ctx: Context, page, cap, existing, extracted) -> None:
        import fitz

        fpage = ctx.pdf[page.page_number - 1]
        w, h = page.width, page.height
        # Per-caption, not per-page: a page routinely carries one ruled
        # table and one borderless one, and skipping the whole page
        # because *a* table was found would silently lose the second.
        if any(
            t.bbox[3] > cap.bbox[1] and t.bbox[1] < cap.bbox[3] + 0.30
            for t in existing
        ):
            return  # a real table already sits against this caption
        # Search from just under the caption down to whatever ends the
        # table: the next real section heading, or the page footer.
        #
        # The subtlety that bites here: a table's own header row is bold
        # and short, so the layout labeller calls it a HEADING. Treating
        # any heading as the terminator therefore collapses the band onto
        # the table's first row and the table is never seen at all. So a
        # terminator must be a *numbered section* heading ("3.2 Safety"),
        # and must sit far enough below the caption to not be the table's
        # own header.
        top = cap.bbox[3]
        bottom = 0.95
        for other in sorted(page.regions, key=lambda r: r.bbox[1]):
            if other.bbox[1] <= top + 0.06:
                continue  # too close: this is table content, not the end
            if other.kind == RegionKind.FOOTER:
                bottom = min(bottom, other.bbox[1])
                break
            if other.kind in (RegionKind.HEADING, RegionKind.TITLE):
                ox0, oy0, ox1, oy1 = other.bbox
                otext = fpage.get_textbox(
                    fitz.Rect(ox0 * w, oy0 * h, ox1 * w, oy1 * h)
                ).strip()
                if re.match(r"^\s*\d+(\.\d+)*\.?\s+\S", otext):
                    bottom = min(bottom, other.bbox[1])
                    break
        if bottom - top < 0.05:
            return

        band = [0.04, max(0.0, top - 0.005), 0.98, min(1.0, bottom)]
        png = ctx.crop(page.page_number, band, pad=0.0)
        resp = await ctx.llm.json(
                    system=(
                        "You are a Table Intelligence Agent. The image contains a table "
                        "that has no ruling lines -- its structure is conveyed by column "
                        "alignment alone. Reconstruct it exactly. Reply with one JSON "
                        "object only."
                    ),
                    prompt=(
                        "Reconstruct the borderless table in this image.\n\n"
                        '{"headers": ["col", ...], "rows": [["cell", ...], ...], '
                        '"confidence": 0-100, "is_table": bool}\n\n'
                        "Every row must have exactly as many cells as `headers`; use \"\" "
                        "for empty cells. Never invent data that is not visible. "
                        "If the image contains no table at all, set is_table false."
                    ),
                    images=[png],
                    max_tokens=4000,
                )
        self.record_llm(ctx, resp, page.page_number, self.name)

        d = resp.data or {}
        if not d.get("rows") or d.get("is_table") is False:
            return

        headers = [str(x) for x in (d.get("headers") or [])]
        rows = [[str(c) if c is not None else "" for c in r] for r in d["rows"]]
        ncols = len(headers) or (len(rows[0]) if rows else 0)
        if ncols < 2 or len(rows) < 2:
            return
        rows = [(r + [""] * ncols)[:ncols] for r in rows]

        region = Region(
            category=RegionCategory.TEXT_TABLE,
            kind=RegionKind.TABLE,
            bbox=band,
            reading_order=cap.reading_order + 1,
            extracting_agent=self.name,
            escalated=True,
            notes="borderless table recovered from its caption via vision model",
        )
        page.regions.append(region)
        ctx.db.flush()

        art = self._artifact(region, headers, rows)
        ctx.db.add(art)
        ctx.db.flush()

        conf = float(d.get("confidence", 85) or 85)
        status = (
            RegionStatus.EXTRACTED
            if conf >= settings.review_confidence_floor
            else RegionStatus.NEEDS_REVIEW
        )
        await ctx.mark(region, page.page_number, status, confidence=conf)
        extracted.append((region, art, page.page_number))

    # ---------------------------------------------------------------- extract
    async def _extract(self, ctx: Context, page: Page, region: Region, pp):
        w, h = page.width, page.height
        x0, y0, x1, y1 = region.bbox
        grid, conf = None, 0.0
        try:
            crop = pp.crop((x0 * w, y0 * h, x1 * w, y1 * h), relative=False, strict=False)
            grid, conf = self._best_native_grid(crop)
        except Exception as e:
            log.warning("pdfplumber table extract failed p%s: %s", page.page_number, e)

        # Escalate genuinely hard tables to vision: merged cells, nested headers
        # and borderless layouts are exactly where line-based extraction fails,
        # and a wrong table is worse than a flagged one.
        if conf < settings.table_confidence_floor and ctx.llm.available:
            png = ctx.crop(page.page_number, region.bbox)
            resp = await ctx.llm.json(
                system=(
                    "You are a Table Intelligence Agent for clinical and scientific documents. "
                    "You reconstruct complex tables exactly: merged cells, nested column headers, "
                    "borderless layouts, footnote markers. Reply with one JSON object only."
                ),
                prompt=(
                    "Reconstruct this table.\n\n"
                    'Return: {"headers": ["col", ...], "rows": [["cell", ...], ...], '
                    '"is_continuation": bool, "is_rotated": bool, '
                    '"footnotes": [{"marker": "*", "text": "..."}], "confidence": 0-100}\n\n'
                    "Rules: every row must have exactly as many cells as `headers`. "
                    "Repeat the value of a merged cell into each cell it spans. "
                    "Use \"\" for genuinely empty cells. Never invent data that is not visible."
                ),
                images=[png],
                max_tokens=6000,
            )
            self.record_llm(ctx, resp, page.page_number, self.name)
            if resp.data and resp.data.get("rows"):
                d = resp.data
                headers = [str(x) for x in (d.get("headers") or [])]
                rows = [[str(c) if c is not None else "" for c in r] for r in d["rows"]]
                ncols = len(headers) or (len(rows[0]) if rows else 0)
                rows = [(r + [""] * ncols)[:ncols] for r in rows]  # enforce rectangularity
                region.escalated = True
                return (
                    self._artifact(
                        region, headers, rows,
                        rotated=bool(d.get("is_rotated")),
                        footnotes=d.get("footnotes") or [],
                        continuation=bool(d.get("is_continuation")),
                    ),
                    float(d.get("confidence", 88) or 88),
                )

        if not grid:
            return None, 0.0

        rows = [[(c or "").strip() for c in r] for r in grid if any(c for c in r)]
        if not rows:
            return None, 0.0
        headers, body = rows[0], rows[1:]
        return self._artifact(region, headers, body), conf

    def _artifact(self, region, headers, rows, *, rotated=False, footnotes=None, continuation=False):
        ncols = len(headers) or (len(rows[0]) if rows else 0)

        def esc_md(c: str) -> str:
            return c.replace("|", "\\|").replace("\n", " ")

        md_lines = []
        if headers:
            md_lines.append("| " + " | ".join(esc_md(h) for h in headers) + " |")
            md_lines.append("|" + "|".join([" --- "] * ncols) + "|")
        for r in rows:
            md_lines.append("| " + " | ".join(esc_md(c) for c in r) + " |")

        def esc_html(c: str) -> str:
            return (
                c.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            )

        html = ["<table>"]
        if headers:
            html.append("<thead><tr>" + "".join(f"<th>{esc_html(h)}</th>" for h in headers) + "</tr></thead>")
        html.append("<tbody>")
        for r in rows:
            html.append("<tr>" + "".join(f"<td>{esc_html(c)}</td>" for c in r) + "</tr>")
        html.append("</tbody></table>")

        import csv as _csv

        buf = io.StringIO()
        wr = _csv.writer(buf, lineterminator="\n")
        if headers:
            wr.writerow(headers)
        wr.writerows(rows)

        art = TableArtifact(
            region_id=region.id,
            n_rows=len(rows),
            n_cols=ncols,
            markdown="\n".join(md_lines),
            html="".join(html),
            csv=buf.getvalue(),
            grid={"headers": headers, "rows": rows},
            is_rotated=rotated,
            footnotes=footnotes or [],
        )
        art._continuation_hint = continuation  # consumed by _stitch
        return art

    def _best_native_grid(self, crop):
        """Best cell grid from the NATIVE TEXT LAYER, as ``(grid, confidence)``.

        Line-based detection runs first (ruling lines -- correct and cheapest for ruled tables).
        Only if that scores below the vision-escalation floor AND the crop actually has a text
        layer do we run a second, text-alignment pass. That pass reconstructs BORDERLESS digital
        tables straight from the glyphs -- otherwise the single biggest driver of slow vision
        escalations on a born-digital clinical document (each escalation is a ~20-50s hosted call).

        Safe by construction: the region is ALREADY a confirmed table, so this only chooses HOW to
        read its cells, never WHETHER a table is present (no phantom-table risk). The result is
        still subject to the same ``table_confidence_floor`` downstream -- a messy/merged/nested
        table that scores below the floor still escalates to vision exactly as before -- so cutting
        the call count never regresses table fidelity: it only skips vision when a clean native
        grid already clears the bar.
        """
        def _compact(g):
            # Drop all-empty rows before scoring. Text-alignment detection inserts phantom blank
            # rows between real ones, and an all-blank row is never data. The artifact builder
            # already drops them downstream, so scoring the COMPACTED grid makes confidence reflect
            # the cells actually kept -- otherwise phantom blanks sink a cleanly-recovered
            # borderless table below the floor (measured: 81 vs the 85 floor) and trigger a needless
            # vision call. Content is unchanged; only the escalation decision gets more accurate.
            return [r for r in g if any((c or "").strip() for c in r)] if g else g

        best_grid, best_conf = None, 0.0
        try:
            found = crop.find_tables() or []
            if found:
                g = _compact(found[0].extract())
                c = self._grid_confidence(g)
                if c > best_conf:
                    best_grid, best_conf = g, c
        except Exception as e:
            log.warning("line-based table extract failed: %s", e)
        if best_conf < settings.table_confidence_floor and getattr(crop, "chars", None):
            try:
                found = crop.find_tables(table_settings={
                    "vertical_strategy": "text",
                    "horizontal_strategy": "text",
                    "snap_tolerance": 4,
                    "join_tolerance": 4,
                }) or []
                for t in found:
                    g = _compact(t.extract())
                    c = self._grid_confidence(g)
                    if c > best_conf:
                        best_grid, best_conf = g, c
            except Exception as e:
                log.warning("text-alignment table extract failed: %s", e)
        return best_grid, best_conf

    @staticmethod
    def _grid_confidence(grid) -> float:
        """Score a recovered grid. Ragged rows and empty cells mean the line
        detector guessed; that is the signal to escalate."""
        if not grid or len(grid) < 2:
            return 0.0
        widths = [len(r) for r in grid]
        if not widths or max(widths) == 0:
            return 0.0
        rect = sum(1 for w in widths if w == max(widths)) / len(widths)
        cells = [c for r in grid for c in r]
        filled = sum(1 for c in cells if c and str(c).strip()) / max(1, len(cells))
        return round(min(99.0, 100 * (0.6 * rect + 0.4 * filled)), 1)

    # ---------------------------------------------------------------- stitch
    def _stitch(self, ctx: Context, extracted) -> None:
        """Link tables that continue across a page break.

        A table is a continuation when it starts near the top of the next page,
        has the same column count, and either repeats the header or the model
        flagged it. Clinical schedule-of-assessments tables routinely run 6+
        pages, and treating each page as an unrelated table makes them useless.
        """
        by_page = sorted(extracted, key=lambda t: (t[2], t[0].reading_order))
        for i in range(1, len(by_page)):
            prev_r, prev_a, prev_p = by_page[i - 1]
            cur_r, cur_a, cur_p = by_page[i]
            if cur_p != prev_p + 1:
                continue
            if cur_a.n_cols != prev_a.n_cols or cur_a.n_cols == 0:
                continue
            starts_high = cur_r.bbox[1] < 0.22
            ends_low = prev_r.bbox[3] > 0.80
            same_header = (
                cur_a.grid.get("headers") == prev_a.grid.get("headers")
                and bool(prev_a.grid.get("headers"))
            )
            hinted = getattr(cur_a, "_continuation_hint", False)
            if (starts_high and ends_low) or same_header or hinted:
                cur_a.continues_from_id = prev_a.id
                cur_r.notes = f"continuation of table on page {prev_p}"
        ctx.db.flush()
