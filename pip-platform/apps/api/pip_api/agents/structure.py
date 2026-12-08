"""Agents 11-12: index (TOC) extraction and document metadata.

The index is a first-class extraction category, not a byproduct. Three sources,
in descending order of trust:

  1. the embedded PDF outline (authored, exact page targets)
  2. parsed TOC pages (dotted leaders -> title + page number)
  3. inferred from heading regions (always available, least precise)

We take the best available and record which one we used, because a downstream
consumer needs to know whether a page target is authoritative or a guess.
"""
from __future__ import annotations

import logging
import re

from ..db.models import (
    Document,
    IndexEntry,
    Region,
    RegionCategory,
    RegionKind,
    RegionStatus,
)
from .base import Agent, Context

log = logging.getLogger("pip.agents.structure")

LEADER_RE = re.compile(r"^(?P<title>.+?)[\s.·…]{2,}(?P<page>\d{1,4})\s*$")


class IndexExtractor(Agent):
    """Agent 11. Table of contents / bookmarks / heading tree."""

    name = "IndexExtractor"
    stage = "index"

    async def run(self, ctx: Context) -> None:
        doc: Document = ctx.document

        entries = self._from_outline(ctx)
        source = "outline"
        if not entries:
            entries = self._from_toc_pages(ctx)
            source = "parsed"
        if not entries:
            entries = self._from_headings(ctx)
            source = "inferred"

        for i, (title, level, target) in enumerate(entries):
            ctx.db.add(
                IndexEntry(
                    document_id=doc.id,
                    title=title[:2000],
                    level=level,
                    target_page=target,
                    ordinal=i,
                    source=source,
                )
            )

        doc.doc_metadata = {
            **(doc.doc_metadata or {}),
            "index": {"source": source, "entries": len(entries)},
        }
        ctx.db.flush()

        # Mark the TOC regions themselves as extracted -- they are content too,
        # and leaving them PENDING would (correctly) fail the coverage check.
        for page in doc.pages:
            for r in page.regions:
                if r.category == RegionCategory.INDEX and r.status == RegionStatus.PENDING:
                    await ctx.mark(
                        r, page.page_number, RegionStatus.EXTRACTED,
                        confidence=95.0, extracting_agent=self.name,
                    )

    def _from_outline(self, ctx: Context):
        out = []
        for item in ctx.pdf.get_toc() or []:
            level, title, page = item[0], item[1], item[2]
            if title and title.strip():
                out.append((title.strip(), max(1, int(level)), int(page) if page > 0 else None))
        return out

    def _from_toc_pages(self, ctx: Context):
        """Parse pages whose text is dominated by dotted-leader lines."""
        out = []
        for page in ctx.document.pages[: min(20, len(ctx.document.pages))]:
            fpage = ctx.pdf[page.page_number - 1]
            lines = [ln.strip() for ln in fpage.get_text().split("\n") if ln.strip()]
            if not lines:
                continue
            hits = [ln for ln in lines if LEADER_RE.match(ln)]
            # Require the page to be *mostly* leaders; a single "see page 4" in a
            # paragraph must not turn a body page into a table of contents.
            if len(hits) < 4 or len(hits) / len(lines) < 0.5:
                continue
            for ln in hits:
                m = LEADER_RE.match(ln)
                title = m.group("title").strip(" .·…")
                indent = len(ln) - len(ln.lstrip())
                num = re.match(r"^(\d+(?:\.\d+)*)", title)
                level = 1 + num.group(1).count(".") if num else min(3, 1 + indent // 4)
                out.append((title, level, int(m.group("page"))))
        return out

    def _from_headings(self, ctx: Context):
        import fitz

        out = []
        for page in ctx.document.pages:
            fpage = ctx.pdf[page.page_number - 1]
            w, h = page.width, page.height
            for r in sorted(page.regions, key=lambda x: x.reading_order):
                if r.kind not in (RegionKind.TITLE, RegionKind.HEADING):
                    continue
                x0, y0, x1, y1 = r.bbox
                text = fpage.get_textbox(fitz.Rect(x0 * w, y0 * h, x1 * w, y1 * h)).strip()
                text = " ".join(text.split())
                if not text:
                    continue
                num = re.match(r"^(\d+(?:\.\d+)*)", text)
                level = 1 + num.group(1).count(".") if num else (1 if r.kind == RegionKind.TITLE else 2)
                out.append((text, level, page.page_number))
        return out


class MetadataExtractor(Agent):
    """Agent 12. Protocol number, sponsor, phase, version, indication, ...

    Regex first: a protocol number matched by a pattern is worth more than one a
    model recalled, because the pattern cannot hallucinate. The LLM fills only
    the fields the patterns missed, and is explicitly instructed to return null
    rather than guess -- a fabricated sponsor on a regulatory document is a far
    worse failure than a blank one.
    """

    name = "MetadataExtractor"
    stage = "metadata"

    PATTERNS = {
        "protocol_number": r"protocol\s*(?:number|no\.?|#|id)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-_/\.]{2,30})",
        "study_id": r"stud(?:y|ies)\s*(?:number|no\.?|id|code)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-_/\.]{2,30})",
        "nct_number": r"(NCT\d{8})",
        "eudract_number": r"(\d{4}-\d{6}-\d{2})",
        "version": r"version\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)*[A-Za-z]?)",
        "phase": r"phase\s*[:\-]?\s*(I{1,3}V?|IV|[1-4])\b",
        "sponsor": r"sponsor\s*[:\-]?\s*([A-Z][A-Za-z0-9&.,\- ]{3,60})",
    }

    async def run(self, ctx: Context) -> None:
        pdf = ctx.pdf
        head = "\n".join(pdf[i].get_text() for i in range(min(5, pdf.page_count)))

        found: dict[str, str | None] = {}
        for field, pat in self.PATTERNS.items():
            m = re.search(pat, head, re.IGNORECASE)
            found[field] = m.group(1).strip() if m else None

        # Trust the file's own metadata for the title before guessing at one.
        info = pdf.metadata or {}
        found["title"] = (info.get("title") or "").strip() or None
        found["author"] = (info.get("author") or "").strip() or None

        missing = [k for k, v in found.items() if not v]
        if missing and ctx.llm.available and head.strip():
            resp = await ctx.llm.json(
                system=(
                    "You are a Metadata Extraction Agent for clinical trial documents. "
                    "Extract only what is literally present in the text. If a field is not "
                    "stated, return null for it. Never infer, never guess, never use outside "
                    "knowledge. Reply with one JSON object only."
                ),
                prompt=(
                    "Extract these fields from the document front matter. "
                    f"Return JSON with exactly these keys: {missing}. "
                    "Every value must be a string copied from the text, or null.\n\n"
                    f"FRONT MATTER:\n{head[:9000]}"
                ),
                max_tokens=900,
            )
            self.record_llm(ctx, resp, None, self.name)
            if resp.data:
                for k in missing:
                    v = resp.data.get(k)
                    if isinstance(v, str) and v.strip() and v.strip().lower() not in ("null", "none", "n/a"):
                        found[k] = v.strip()

        confidence = 100 * sum(1 for v in found.values() if v) / max(1, len(found))
        ctx.document.doc_metadata = {
            **(ctx.document.doc_metadata or {}),
            "fields": found,
            "field_coverage_pct": round(confidence, 1),
        }
        ctx.db.flush()
