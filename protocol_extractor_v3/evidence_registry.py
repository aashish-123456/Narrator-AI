"""Normalized cross-source Evidence Registry (Master Build Prompt §3).

The bridge between Gemma 4B EXTRACTION and the GPT-OSS semantic layer: it normalizes EVERY piece of
Protocol / SAP / TLF content (paragraphs, tables, figures, listings) into a single evidence
representation with full provenance, so downstream routing/synthesis can ask "what evidence does
this CSR heading need, and where in the whole package does it live?" — independent of source numbering.

Design (study-agnostic, no hardcoded study/table/section rules):
  * one EvidenceItem per extracted region (EV-000001 …), content_type PARAGRAPH/TABLE/FIGURE/LISTING;
  * source_type PROTOCOL/SAP/TLF and source_origin SEPARATE_DOCUMENT/EMBEDDED — a combined
    Protocol+SAP file yields PROTOCOL items (pp before the SAP) and EMBEDDED SAP items (pp in the
    SAP range), via study_package_gate.detect_embedded_sources;
  * evidence_status = PLANNED (Protocol) / PLANNED_METHOD (SAP) / ACTUAL (TLF) — the planned-vs-
    method-vs-observed distinction (§5), overridable per item;
  * a cheap deterministic `domain`/`semantic_type` first pass (evidence_router.classify_domains);
    the GPT-OSS semantic classification (§9) is an on-demand layer that consumes these items.
This module only READS already-extracted pip results; it never re-extracts and never writes Word.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from csr_exc import swallow

PARAGRAPH, TABLE, FIGURE, LISTING = "PARAGRAPH", "TABLE", "FIGURE", "LISTING"
PLANNED, PLANNED_METHOD, ACTUAL, ARTIFACT = "PLANNED", "PLANNED_METHOD", "ACTUAL", "ARTIFACT"

# source_type -> default evidence_status (planned / method / observed), spec §5
_STATUS = {"PROTOCOL": PLANNED, "SAP": PLANNED_METHOD, "TLF": ACTUAL}
_LISTING_RE = re.compile(r"\blisting\b|line\s+listing|by\s+(patient|subject)", re.I)


@dataclass
class EvidenceItem:
    evidence_id: str
    source_document: str
    source_type: str                 # PROTOCOL | SAP | TLF
    source_origin: str = "SEPARATE_DOCUMENT"   # SEPARATE_DOCUMENT | EMBEDDED
    source_page: int = 0
    source_heading: str = ""
    content_type: str = PARAGRAPH
    title: str = ""
    caption: str = ""
    content: str = ""
    table_data: object = None        # grid dict for tables
    source_order: int = 0
    study_id: str = ""
    evidence_status: str = PLANNED
    domain: str = ""                 # deterministic first-pass domain (classify_domains)
    semantic_type: str = ""          # filled later by the GPT-OSS semantic pass (optional)

    def provenance(self) -> dict:
        return {"source_document": self.source_document, "source_type": self.source_type,
                "source_origin": self.source_origin, "source_page": self.source_page,
                "source_heading": self.source_heading}

    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in ("evidence_id", "source_document", "source_type",
             "source_origin", "source_page", "source_heading", "content_type", "title", "caption",
             "source_order", "study_id", "evidence_status", "domain", "semantic_type")}
        d["content"] = (self.content or "")[:400]
        d["has_table"] = self.table_data is not None
        return d


@dataclass
class EvidenceRegistry:
    items: list = field(default_factory=list)
    study_id: str = ""
    canonical: dict = field(default_factory=dict)

    def by_source(self, source_type: str) -> list:
        return [e for e in self.items if e.source_type == source_type]

    def tables(self) -> list:
        return [e for e in self.items if e.content_type in (TABLE, LISTING)]

    def figures(self) -> list:
        return [e for e in self.items if e.content_type == FIGURE]

    def summary(self) -> dict:
        from collections import Counter
        return {"total": len(self.items), "study_id": self.study_id,
                "by_source": dict(Counter(e.source_type for e in self.items)),
                "by_type": dict(Counter(e.content_type for e in self.items)),
                "by_origin": dict(Counter(e.source_origin for e in self.items)),
                "by_status": dict(Counter(e.evidence_status for e in self.items))}


# Domain specificity order (most specific first) for tagging a region that matches several domains.
# Specific safety subdomains beat the generic 'ae'; results beat planned families; keeps the §12
# AE/SAE/Deaths/Labs/Vitals separation and the §10/§11 routing clean. Study-agnostic.
_DOMAIN_PRECEDENCE = ["death", "sae", "labs", "vitals", "exposure", "deviations", "disposition",
                      "demographics", "compliance", "duration", "efficacy", "ae", "statistics",
                      "eligibility", "treatment", "blinding", "concomitant", "objectives", "design",
                      "design_discussion", "timing", "location", "ethics", "administrative",
                      "amendments", "data_quality", "introduction", "population", "safety", "plan"]


def _region_text(r) -> str:
    return (getattr(r, "text", "") or getattr(r, "description", "") or "").strip()


def _flatten_grid(grid, cap_chars: int = 4000) -> str:
    """Render a table grid (headers + rows) into searchable plain text so the numbers, row/column
    labels and statistical measures a TLF carries are visible to candidate retrieval and domain
    classification (Master prompt §3: never reduce a table to its title). The original grid is kept
    verbatim in EvidenceItem.table_data; this is only the search surface."""
    if not isinstance(grid, dict):
        return ""
    parts = []
    headers = grid.get("headers") or grid.get("columns") or []
    if headers:
        parts.append(" | ".join(str(h) for h in headers if str(h).strip()))
    for row in (grid.get("rows") or []):
        try:
            cells = [str(c) for c in row]
        except TypeError:
            cells = [str(row)]
        line = " | ".join(c for c in cells if c.strip())
        if line:
            parts.append(line)
        if sum(len(p) for p in parts) > cap_chars:
            break
    return "\n".join(parts)[:cap_chars]


def _region_caption(r) -> str:
    cap = (getattr(r, "caption", "") or "").strip()
    fns = getattr(r, "footnotes", None) or ([getattr(r, "footnote", "")] if getattr(r, "footnote", "") else [])
    fn = " ".join(str(f).strip() for f in fns if str(f).strip())
    return "  ".join(p for p in (cap, fn) if p).strip()


def _region_content_type(r) -> str:
    k = (getattr(r, "kind", "") or "").lower()
    if k in ("table",) or getattr(r, "table_grid", None) or getattr(r, "table_cols", None):
        return TABLE
    if k in ("figure", "flowchart", "graph", "image", "chart"):
        return FIGURE
    return PARAGRAPH


def _normalize_doc(result, source_type: str, filename: str, start_order: int,
                   study_id: str, sap_range=None) -> list:
    """One pip ExtractionResult -> EvidenceItems. `sap_range` (0-indexed [start,end)) marks pages
    whose items are the EMBEDDED SAP within a combined protocol document."""
    out = []
    order = start_order
    last_title = ""
    for pno, page in enumerate(getattr(result, "pages", []) or []):
        regions = sorted(getattr(page, "regions", []) or [],
                         key=lambda r: getattr(r, "reading_order", 0) or 0)
        for r in regions:
            kind = (getattr(r, "kind", "") or "").lower()
            txt = _region_text(r)
            ctype = _region_content_type(r)
            grid = getattr(r, "table_grid", None)
            if kind == "title" and txt:
                last_title = txt[:120]
            if not txt and grid is None:
                continue
            # combined doc: items on SAP pages become EMBEDDED SAP, else PROTOCOL
            st, origin = source_type, "SEPARATE_DOCUMENT"
            if sap_range is not None and sap_range[0] <= pno < sap_range[1]:
                st, origin = "SAP", "EMBEDDED"
            caption = _region_caption(r)
            # Tables/figures/listings carry their full structure as searchable content (§3): the
            # grid's headers/rows/labels/values plus caption+footnotes, not just the title.
            search_text = txt
            if ctype in (TABLE, LISTING):
                flat = _flatten_grid(grid)
                search_text = "\n".join(p for p in (txt, caption, flat) if p).strip()
            elif ctype == FIGURE and caption:
                search_text = "\n".join(p for p in (txt, caption) if p).strip()
            if ctype == TABLE and _LISTING_RE.search(search_text or ""):
                ctype = LISTING
            # a title for artifacts: the region text, else the caption, else the first grid line
            art_title = (txt or caption or (_flatten_grid(grid).split("\n")[0] if grid else ""))[:120]
            item = EvidenceItem(
                evidence_id=f"EV-{order:06d}", source_document=filename, source_type=st,
                source_origin=origin, source_page=getattr(r, "page", pno) or pno,
                source_heading=last_title, content_type=ctype,
                title=(art_title if ctype in (TABLE, FIGURE, LISTING) else ""),
                caption=caption,
                content=search_text, table_data=grid, source_order=order, study_id=study_id,
                evidence_status=_STATUS.get(st, PLANNED))
            # cheap deterministic domain tag (study-agnostic vocabulary). When a region matches
            # several domains, pick the MOST SPECIFIC by precedence — so a "Serious Adverse Events"
            # table (matches both 'adverse event' and 'serious adverse') is tagged `sae`, not `ae`,
            # and a deaths/mortality table is `death` not `ae`. Alphabetical order would wrongly pick
            # 'ae'; this is what lets §12.2(AE) vs §12.3(SAE) vs §12.4(Deaths) separate correctly.
            try:
                import evidence_router as _er
                doms = _er.classify_domains(item)
                if doms:
                    item.domain = next((d for d in _DOMAIN_PRECEDENCE if d in doms), sorted(doms)[0])
            except Exception as _csr_exc:
                swallow(_csr_exc, "evidence_registry")
            out.append(item)
            order += 1
    return out


def build_registry(docs: list) -> EvidenceRegistry:
    """Normalize a study package (list of {kind,result,name}) into one Evidence Registry. The
    protocol anchors identity (reuses study_package_gate); a combined Protocol+SAP file is split
    into PROTOCOL and EMBEDDED-SAP items by the detected SAP page range. TLF/SAP files add their
    own items. Foreign-study documents should be gated out BEFORE this (package integrity gate)."""
    reg = EvidenceRegistry()
    proto = next((d for d in (docs or []) if d.get("kind") == "protocol"), None)
    study_id = ""
    if proto is not None:
        try:
            import study_package_gate as _spg
            canon = _spg.canonical_fingerprint(proto["result"])
            reg.canonical = {k: v for k, v in canon.items() if k != "_ctx"}
            study_id = canon.get("study_id") or canon.get("protocol_number") or ""
        except Exception as _csr_exc:
            swallow(_csr_exc, "evidence_registry")
    reg.study_id = study_id

    order = 1
    for d in (docs or []):
        kind = (d.get("kind") or "other").upper()
        st = kind if kind in ("PROTOCOL", "SAP", "TLF") else "TLF"
        sap_range = None
        if d is proto:
            try:
                import study_package_gate as _spg
                seg = _spg.detect_embedded_sources(d["result"])
                emb = next((s for s in seg if s.logical_role == "SAP"
                            and s.source_origin == "EMBEDDED" and s.page_start > 1), None)
                if emb is not None:
                    sap_range = (emb.page_start - 1, emb.page_end)
            except Exception:
                sap_range = None
        items = _normalize_doc(d["result"], st, d.get("name", kind.lower()), order,
                               study_id, sap_range=sap_range)
        reg.items.extend(items)
        order += len(items) + 1
    return reg
