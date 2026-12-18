"""Dynamic-routing -> CSRItem adapter (P2 — module 3, new, inert).

Turns the section-NAME-driven routing decisions (csr_dynamic_router.route_all) into the
`csr_assembly.CSRItem` list that the UNCHANGED exporter already consumes. The dynamic router
decides WHERE each piece of evidence belongs (by reading the section/subsection name); this
module assembles the placed items WITHOUT re-rendering anything and WITHOUT fabricating prose.

Design (why this is low-risk):
  * Tables / figures / listings keep the FAITHFUL legacy-rendered CSRItem. The P1 overlay
    (`registry_tlf_adapter.reconcile`) tags every legacy CSRItem with its registry `evidence_id`;
    we look the item up by that id and only change its `section` / `section_name` to the routed
    target. Markdown, footnote and formal_caption are the proven legacy output — untouched.
  * A routed item with NO legacy counterpart (narrative protocol/SAP context, or a bare figure
    that the legacy table pass never produced) is built directly from its registry EvidenceItem:
    content -> markdown, title/caption -> formal_caption, no invented summary.
  * The SAME source item may be placed under several headings (allowed — duplicate placement is a
    product rule); each placement yields its own retargeted CSRItem.
  * NOTHING is dropped silently and NOTHING is fabricated: a legacy item the router never placed
    is returned in `review_required` with `review_status = REVIEW_REQUIRED`, never filled with
    fallback prose and never deleted.
  * Summaries stay the job of the existing content-build summary pass. An optional `summarizer`
    callable may be injected (dependency injection, for callers that already have one); if absent,
    `.summary` is left for the downstream pass to fill. This module never writes a summary itself.

Imported by nothing in production until the (gated) CSR_DYNAMIC_ROUTING wiring is approved.
No import-time side effects (all heavy imports are lazy, inside functions).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field


# provenance attribute names stamped onto a routed CSRItem (additive; CSRItem is unslotted)
_ROUTE_ATTRS = ("routed_by", "routed_status", "placed_in", "placement_kind")

REVIEW_REQUIRED = "REVIEW_REQUIRED"


@dataclass
class DynamicPlacementResult:
    placed: list = field(default_factory=list)            # list[CSRItem], retargeted by name
    review_required: list = field(default_factory=list)   # list[CSRItem] never placed (kept, flagged)
    routing: dict = field(default_factory=dict)           # {section: HeadingRouting}
    built_from_registry: int = 0                          # placements with no legacy counterpart
    vetoed: list = field(default_factory=list)            # [{section,evidence_id,title,reason}]
    stats: dict = field(default_factory=dict)

    def sections(self) -> list:
        return sorted({getattr(i, "section", "") for i in self.placed})


# --------------------------------------------------------------------------- helpers

def _norm(s) -> str:
    import re
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def _split_caption_footnote(ev) -> tuple[str, str]:
    """A registry EvidenceItem joins caption + footnotes into `caption`. Keep the first line as the
    formal caption and the remainder (if any) as the footnote. Conservative: no regex surgery."""
    cap = (getattr(ev, "caption", "") or "").strip()
    title = (getattr(ev, "title", "") or "").strip()
    if not cap:
        return title, ""
    parts = cap.split("\n", 1)
    head = parts[0].strip()
    rest = parts[1].strip() if len(parts) > 1 else ""
    return (head or title), rest


def _evidence_markdown(ev) -> str:
    """Faithful-ish markdown for an evidence item with no legacy CSRItem. Prefer a rendered grid;
    else the verbatim-ish content surface. Never invents content."""
    grid = getattr(ev, "table_data", None)
    if grid:
        md = _grid_to_markdown(grid)
        if md:
            return md
    return (getattr(ev, "content", "") or "").strip()


def _grid_to_markdown(grid) -> str:
    """Render a {headers, rows} grid dict to a GitHub-style markdown table. Pure/offline; used only
    for registry-built fallback items (tables with a legacy CSRItem keep their proven markdown)."""
    try:
        headers = [str(h) for h in (grid.get("headers") or [])]
        rows = [[str(c) for c in r] for r in (grid.get("rows") or [])]
    except Exception:
        return ""
    if not headers and not rows:
        return ""
    if not headers and rows:
        headers = [""] * len(rows[0])
    ncol = max([len(headers)] + [len(r) for r in rows]) if rows else len(headers)
    headers = headers + [""] * (ncol - len(headers))

    def _row(cells):
        cells = list(cells) + [""] * (ncol - len(cells))
        return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"

    out = [_row(headers), "| " + " | ".join(["---"] * ncol) + " |"]
    out += [_row(r) for r in rows]
    return "\n".join(out)


def _csritem_from_evidence(ev, section: str, section_name: str, kind: str):
    """Build a CSRItem directly from a registry EvidenceItem (narrative context, or a table/figure
    with no legacy counterpart). No summary is invented."""
    import csr_assembly as _assembly
    formal_caption, footnote = _split_caption_footnote(ev)
    it = _assembly.CSRItem(
        key=getattr(ev, "evidence_id", "") or f"DYN-{id(ev)}",
        source=(getattr(ev, "source_type", "") or "").lower(),
        section=str(section),
        section_name=str(section_name),
        name=(getattr(ev, "title", "") or formal_caption or "Evidence"),
        markdown=_evidence_markdown(ev),
        summary="",
        footnote=footnote,
        formal_caption=formal_caption,
    )
    it.evidence_id = getattr(ev, "evidence_id", "") or ""
    it.evidence_status = getattr(ev, "evidence_status", "") or ""
    it.study_id = getattr(ev, "study_id", "") or ""
    return it


def _retarget(legacy_item, section: str, section_name: str, kind: str, status: str):
    """Copy a faithful legacy CSRItem and point it at the routed section. The copy keeps all proven
    rendering (markdown/footnote/formal_caption) and gains dynamic-routing provenance. A copy (not a
    mutation) so the same source item can also be placed under another heading."""
    it = copy.copy(legacy_item)
    it.section = str(section)
    it.section_name = str(section_name)
    it.routed_by = "dynamic"
    it.routed_status = status
    it.placed_in = str(section)
    it.placement_kind = kind
    return it


# --------------------------------------------------------------------------- outline

def outline() -> list:
    """The study-AGNOSTIC CSR heading outline to route against: ordered (section_number,
    section_title) pairs taken from the authoritative ICH E3 contract. Document-set independent —
    the same outline drives routing for any Protocol/SAP/TLF set. Lazy import; no side effects."""
    import csr_ich_e3_guidance as g
    return [(num, (spec or {}).get("title", num)) for num, spec in g.ICH_E3.items()]


# --------------------------------------------------------------------------- public entry

def assemble(legacy_items, registry, headings, *, rc=None, study_ctx=None,
             generation_id: str = "", use_rulebook: bool = True,
             summarizer=None) -> DynamicPlacementResult:
    """Produce the CSRItem list for the exporter from section-NAME-driven routing.

    legacy_items : the faithful legacy CSRItems (from csr_assembly.collect_tlf_items).
    registry     : an EvidenceRegistry (P1) built from the same sources.
    headings     : ordered iterable of (section_number, section_name) — the CSR outline.
    summarizer   : optional callable(CSRItem) -> str; if given, fills .summary per placed item.
                   If None, .summary is left for the existing downstream summary pass. Never fabricated here.
    """
    import csr_dynamic_router as router
    import registry_tlf_adapter as overlay

    # 1. Tag every faithful legacy item with its registry evidence_id (reuse the P1 overlay).
    overlay.reconcile(list(legacy_items or []), registry)
    by_eid = {}
    for it in legacy_items or []:
        eid = getattr(it, "evidence_id", "") or ""
        if eid:
            by_eid.setdefault(eid, it)

    # 2. Route the whole CSR by section NAME (LLM-first, with the hard guardrails).
    routing = router.route_all(headings, registry, rc=rc, study_ctx=study_ctx,
                               generation_id=generation_id, use_rulebook=use_rulebook)

    placed: list = []
    vetoed: list = []
    built_from_registry = 0
    placed_eids: set = set()

    bucket_kind = (("tables", "table"), ("figures", "figure"), ("listings", "listing"),
                   ("protocol_context", "protocol"), ("sap_context", "sap"))

    for section, hr in routing.items():
        name = getattr(hr, "heading", "") or section
        status = getattr(hr, "status", "REVIEW_REQUIRED")
        for attr, kind in bucket_kind:
            for ev in getattr(hr, attr, []) or []:
                eid = getattr(ev, "evidence_id", "") or ""
                legacy = by_eid.get(eid) if eid else None
                if legacy is not None and kind in ("table", "figure", "listing"):
                    placed.append(_retarget(legacy, section, name, kind, status))
                else:
                    placed.append(_csritem_from_evidence(ev, section, name, kind))
                    built_from_registry += 1
                if eid:
                    placed_eids.add(eid)
        for v in getattr(hr, "vetoed", []) or []:
            vetoed.append({"section": section, **(v if isinstance(v, dict) else {"reason": str(v)})})

    # 3. Optional summary fill (dependency-injected). Never fabricates — only runs a caller's engine.
    if summarizer is not None:
        for it in placed:
            try:
                if not getattr(it, "summary", ""):
                    it.summary = summarizer(it) or ""
            except Exception:
                pass  # a summary failure never drops or corrupts a placed item

    # 4. NOTHING dropped: a faithful legacy item the router never placed is returned for review.
    review_required: list = []
    for it in legacy_items or []:
        eid = getattr(it, "evidence_id", "") or ""
        if eid and eid in placed_eids:
            continue
        rv = copy.copy(it)
        rv.review_status = REVIEW_REQUIRED
        rv.routed_by = "dynamic"
        rv.routed_status = "UNPLACED"
        review_required.append(rv)

    result = DynamicPlacementResult(
        placed=placed, review_required=review_required, routing=routing,
        built_from_registry=built_from_registry, vetoed=vetoed,
        stats={"headings": len(routing), "placed": len(placed),
               "built_from_registry": built_from_registry,
               "review_required": len(review_required), "vetoed": len(vetoed),
               "legacy_items": len(legacy_items or [])},
    )
    return result
