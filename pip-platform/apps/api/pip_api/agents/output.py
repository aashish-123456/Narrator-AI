"""Agents 15-16: output generation.

Everything emitted here carries provenance. A markdown heading is not just a
heading -- it is anchored to (page, bbox, agent, confidence), so a reviewer
reading the export can always get back to the pixels it came from. That
round-trip is the difference between an extraction you can sign off on and one
you have to re-check by hand.
"""
from __future__ import annotations

import io
import json
import logging
import zipfile
from collections import defaultdict

from ..adapters.storage import doc_key, storage
from ..db.models import (
    ExportArtifact,
    IndexEntry,
    Page,
    Region,
    RegionCategory,
    RegionKind,
    RegionStatus,
)
from .base import Agent, Context

log = logging.getLogger("pip.agents.output")

DONE = (RegionStatus.EXTRACTED, RegionStatus.NEEDS_REVIEW)


class OutputGenerator(Agent):
    """Agents 15 + 16. Markdown, JSON, CSVs, segment PDFs, ZIP package."""

    name = "OutputGenerator"
    stage = "export"

    async def run(self, ctx: Context) -> None:
        md = self._markdown(ctx)
        js = self._json(ctx)
        tables = self._tables_csv(ctx)
        segments = self._segment_pdfs(ctx)

        self._save(ctx, "markdown", "document.md", md.encode("utf-8"), "Full document (Markdown)")
        self._save(ctx, "json", "document.json", js.encode("utf-8"), "Structured extraction (JSON)")
        for name, csv_text in tables:
            self._save(ctx, "csv", f"tables/{name}", csv_text.encode("utf-8"), name)
        for name, pdf_bytes in segments:
            self._save(ctx, "segment_pdf", f"segments/{name}", pdf_bytes, name)

        self._save(
            ctx, "zip", "extraction_package.zip",
            self._zip(ctx, md, js, tables, segments),
            "Complete extraction package",
        )
        ctx.db.flush()

    # -------------------------------------------------------------- markdown
    def _markdown(self, ctx: Context) -> str:
        doc = ctx.document
        meta = (doc.doc_metadata or {}).get("fields", {})

        out: list[str] = []
        out.append(f"# {meta.get('title') or doc.filename}\n")
        out.append("<!-- Extracted by Protocol Intelligence Platform -->")
        out.append(
            f"<!-- document={doc.id} coverage={doc.coverage_pct}% "
            f"confidence={doc.confidence}% type={doc.document_type} -->\n"
        )

        if any(meta.values()):
            out.append("## Document Metadata\n")
            out.append("| Field | Value |")
            out.append("| --- | --- |")
            for k, v in meta.items():
                if v:
                    out.append(f"| {k.replace('_', ' ').title()} | {v} |")
            out.append("")

        idx = (
            ctx.db.query(IndexEntry)
            .filter(IndexEntry.document_id == doc.id)
            .order_by(IndexEntry.ordinal)
            .all()
        )
        if idx:
            out.append("## Table of Contents\n")
            for e in idx:
                pg = f" — p.{e.target_page}" if e.target_page else ""
                out.append(f"{'  ' * (e.level - 1)}- {e.title}{pg}")
            out.append("")

        out.append("---\n")

        for page in doc.pages:
            regions = sorted(
                [r for r in page.regions if r.status in DONE],
                key=lambda r: r.reading_order,
            )
            if not regions:
                continue
            out.append(f"\n<!-- page {page.page_number} | coverage {page.coverage_pct}% -->\n")

            for r in regions:
                # Provenance anchor: every block is traceable back to its pixels.
                bbox = ",".join(f"{v:.4f}" for v in r.bbox)
                out.append(
                    f"<!-- region id={str(r.id)[:8]} page={page.page_number} bbox=[{bbox}] "
                    f"agent={r.extracting_agent} confidence={r.confidence:.1f} "
                    f"status={r.status.value} -->"
                )
                out.append(self._render(r, page))
                out.append("")

        return "\n".join(out).strip() + "\n"

    def _render(self, r: Region, page: Page) -> str:
        if r.kind == RegionKind.TABLE and r.table:
            cap = r.table.markdown
            notes = ""
            if r.table.continues_from_id:
                notes = f"\n\n*(continues a table from an earlier page)*"
            if r.table.footnotes:
                fns = "\n".join(
                    f"- **{f.get('marker', '*')}** {f.get('text', '')}" for f in r.table.footnotes
                )
                notes += f"\n\n{fns}"
            return cap + notes

        if r.category in (RegionCategory.VISUAL, RegionCategory.DIAGRAM) and r.visual:
            v = r.visual
            alt = (v.description or "figure").replace("\n", " ")[:200]
            rel = v.storage_key.split("/", 2)[-1]  # path inside the export package
            parts = [f"![{alt}]({rel})"]
            if v.description:
                parts.append(f"\n**Figure description.** {v.description}")
            if v.ocr_text.strip():
                parts.append(f"\n**Text in figure.** {v.ocr_text.strip()}")
            if v.graph and v.graph.get("nodes"):
                # A flowchart as a Mermaid graph: renderable, diffable, queryable.
                parts.append("\n```mermaid\nflowchart TD")
                for n in v.graph["nodes"]:
                    label = str(n.get("label", "")).replace('"', "'")
                    detail = str(n.get("detail") or "")
                    if detail:
                        label = f"{label}<br/>{detail}".replace('"', "'")
                    parts.append(f'    {n.get("id")}["{label}"]')
                for e in v.graph.get("edges", []):
                    lbl = str(e.get("label") or "").replace('"', "'")
                    arrow = f'-- "{lbl}" -->' if lbl else "-->"
                    parts.append(f'    {e.get("from")} {arrow} {e.get("to")}')
                parts.append("```")
            return "\n".join(parts)

        if r.category == RegionCategory.CAPTION and r.caption:
            c = r.caption
            orphan = "" if c.target_region_id else "  <!-- orphan: no target found -->"
            return f"*{c.text}*{orphan}"

        if r.text_block:
            return r.text_block.markdown or r.text_block.raw_text
        return ""

    # ------------------------------------------------------------------ json
    def _json(self, ctx: Context) -> str:
        doc = ctx.document
        payload = {
            "document": {
                "id": str(doc.id),
                "filename": doc.filename,
                "type": doc.document_type,
                "source_quality": doc.source_quality,
                "page_count": doc.page_count,
                "coverage_pct": doc.coverage_pct,
                "confidence": doc.confidence,
                "metadata": doc.doc_metadata,
            },
            "index": [
                {"title": e.title, "level": e.level, "page": e.target_page, "source": e.source}
                for e in ctx.db.query(IndexEntry)
                .filter(IndexEntry.document_id == doc.id)
                .order_by(IndexEntry.ordinal)
                .all()
            ],
            "pages": [],
        }

        for page in doc.pages:
            pj = {
                "page_number": page.page_number,
                "kind": page.kind.value,
                "size": {"width": page.width, "height": page.height},
                "coverage_pct": page.coverage_pct,
                "coverage_detail": page.coverage_detail,
                "confidence": page.confidence,
                "regions": [],
            }
            for r in sorted(page.regions, key=lambda x: x.reading_order):
                rj = {
                    "id": str(r.id),
                    "category": r.category.value,
                    "kind": r.kind.value,
                    "status": r.status.value,
                    "bbox": r.bbox,
                    "reading_order": r.reading_order,
                    # Provenance, on every single element.
                    "provenance": {
                        "page": page.page_number,
                        "bbox": r.bbox,
                        "agent": r.extracting_agent,
                        "confidence": r.confidence,
                        "escalated_to_vlm": r.escalated,
                    },
                    "notes": r.notes,
                }
                if r.text_block:
                    rj["text"] = r.text_block.raw_text
                    rj["markdown"] = r.text_block.markdown
                    rj["ocr_engines"] = r.text_block.ocr_engines
                if r.table:
                    rj["table"] = {
                        "rows": r.table.n_rows,
                        "cols": r.table.n_cols,
                        "grid": r.table.grid,
                        "markdown": r.table.markdown,
                        "html": r.table.html,
                        "csv": r.table.csv,
                        "is_rotated": r.table.is_rotated,
                        "footnotes": r.table.footnotes,
                        "continues_from": str(r.table.continues_from_id)
                        if r.table.continues_from_id else None,
                    }
                if r.visual:
                    rj["visual"] = {
                        "storage_key": r.visual.storage_key,
                        "diagram_type": r.visual.diagram_type,
                        "description": r.visual.description,
                        "text_in_image": r.visual.ocr_text,
                        "graph": r.visual.graph,
                    }
                if r.caption:
                    rj["caption"] = {
                        "label": r.caption.label,
                        "text": r.caption.text,
                        "target_region_id": str(r.caption.target_region_id)
                        if r.caption.target_region_id else None,
                        "link_confidence": r.caption.link_confidence,
                    }
                pj["regions"].append(rj)
            payload["pages"].append(pj)

        return json.dumps(payload, indent=2, ensure_ascii=False)

    # ---------------------------------------------------------------- tables
    def _tables_csv(self, ctx: Context) -> list[tuple[str, str]]:
        out = []
        for page in ctx.document.pages:
            for r in page.regions:
                if r.table and r.table.csv.strip():
                    # Continuations get a suffix so a 6-page schedule table lands
                    # as an obvious ordered set rather than six unrelated files.
                    suffix = "_cont" if r.table.continues_from_id else ""
                    out.append((f"page{page.page_number:03d}_table_{str(r.id)[:8]}{suffix}.csv",
                                r.table.csv))
        return out

    # ---------------------------------------------------------- segment pdfs
    def _segment_pdfs(self, ctx: Context) -> list[tuple[str, bytes]]:
        """Split the source PDF into one file per top-level section.

        Driven by the index the IndexExtractor built. If it has no reliable page
        targets there is nothing to split on, and we return nothing rather than
        emitting arbitrary fixed-size chunks that would look like sections but
        cut through the middle of them.
        """
        import fitz

        doc = ctx.document
        entries = (
            ctx.db.query(IndexEntry)
            .filter(IndexEntry.document_id == doc.id, IndexEntry.level == 1)
            .order_by(IndexEntry.ordinal)
            .all()
        )
        starts = [(e.title, e.target_page) for e in entries if e.target_page]
        # De-duplicate and keep ascending page order.
        seen, clean = set(), []
        for title, pg in sorted(starts, key=lambda x: x[1]):
            if pg in seen:
                continue
            seen.add(pg)
            clean.append((title, pg))

        if len(clean) < 2:
            return []

        out: list[tuple[str, bytes]] = []
        total = ctx.pdf.page_count
        for i, (title, start) in enumerate(clean):
            end = clean[i + 1][1] - 1 if i + 1 < len(clean) else total
            start = max(1, min(start, total))
            end = max(start, min(end, total))

            seg = fitz.open()
            seg.insert_pdf(ctx.pdf, from_page=start - 1, to_page=end - 1)
            safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in title)[:60].strip()
            out.append((f"{i + 1:02d}_{safe or 'section'}.pdf", seg.tobytes()))
            seg.close()
        return out

    # ------------------------------------------------------------------- zip
    def _zip(self, ctx, md: str, js: str, tables, segments) -> bytes:
        buf = io.BytesIO()
        st = storage()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("document.md", md)
            z.writestr("document.json", js)
            for name, csv_text in tables:
                z.writestr(f"tables/{name}", csv_text)
            for name, pdf_bytes in segments:
                z.writestr(f"segments/{name}", pdf_bytes)
            # Figures, under the same relative paths the markdown links to.
            for page in ctx.document.pages:
                for r in page.regions:
                    if r.visual and st.exists(r.visual.storage_key):
                        rel = r.visual.storage_key.split("/", 2)[-1]
                        z.writestr(rel, st.get(r.visual.storage_key))
            z.writestr(
                "COVERAGE.json",
                json.dumps(
                    {
                        "document_coverage_pct": ctx.document.coverage_pct,
                        "confidence": ctx.document.confidence,
                        "pages": [
                            {
                                "page": p.page_number,
                                "coverage_pct": p.coverage_pct,
                                "detail": p.coverage_detail,
                            }
                            for p in ctx.document.pages
                        ],
                        "qa": (ctx.document.doc_metadata or {}).get("qa", {}),
                    },
                    indent=2,
                ),
            )
        return buf.getvalue()

    # ------------------------------------------------------------------ save
    def _save(self, ctx: Context, fmt: str, name: str, data: bytes, label: str) -> None:
        key = doc_key(ctx.document.org_id, ctx.document.id, "exports", name)
        storage().put(key, data)
        ctx.db.add(
            ExportArtifact(
                document_id=ctx.document.id,
                fmt=fmt,
                label=label,
                storage_key=key,
                size_bytes=len(data),
            )
        )
