"""Protocol Intelligence Platform — the PDF Analysis screen.

Presentation only. All extraction is done by the 18-agent pipeline via
`pip_bridge`; all styling comes from `pip_theme`. Nothing here parses a PDF and
nothing here invents a colour.

Layout:
    header bar  -> product + live provider status
    drop zone   -> upload + Extract
    result head -> coverage ring, chips, stat tiles
    tabs        -> Workspace | Segments | Tables | Images | Index | Export | QA
"""
from __future__ import annotations

import streamlit as st
import streamlit.components.v1 as components

import pip_theme
from pdf_workspace import MAX_EMBEDDED_PAGES, workspace_html
from pip_bridge import CATEGORY_LABEL, ExtractionResult, extract_pdf, provider_info
from table_render import table_html, table_json, table_pdf

STAGES = [
    ("classification", "Classify"), ("layout", "Layout"), ("text", "Text"),
    ("ocr", "OCR"), ("tables", "Tables"), ("visuals", "Images"),
    ("diagrams", "Diagrams"), ("captions", "Captions"), ("structure", "Index"),
    ("validation", "Validate"), ("export", "Export"),
]


# ======================================================================= entry
def render_pdf_extractor() -> None:
    pip_theme.inject()
    _header()

    st.markdown('<div class="pip-sec" style="margin:14px 0 6px;">Upload document</div>',
                unsafe_allow_html=True)
    uploaded = st.file_uploader(
        "Upload document",
        type="pdf",
        label_visibility="collapsed",
        help="Native, scanned, image-only or hybrid. Encrypted PDFs are supported.",
    )
    if uploaded:
        # The action only appears once there is something to act on, so the
        # primary button is never a dead control.
        _, go = st.columns([3, 1])
        if go.button(f"Extract  ·  {uploaded.name[:28]}",
                     type="primary", use_container_width=True):
            _run(uploaded)

    result: ExtractionResult | None = st.session_state.get("pip_result")
    if result is None:
        if not uploaded:
            _hero()
        return

    _result_head(result)

    tabs = st.tabs(
        ["Workspace", "Segments", "Tables", "Images & diagrams",
         "Index", "Export", "Coverage & QA"]
    )
    with tabs[0]:
        _workspace(result)
    with tabs[1]:
        _segments(result)
    with tabs[2]:
        _tables(result)
    with tabs[3]:
        _visuals(result)
    with tabs[4]:
        _index(result)
    with tabs[5]:
        _exports(result)
    with tabs[6]:
        _qa(result)


# ====================================================================== header
def _header() -> None:
    """Enterprise top bar: brand mark, breadcrumb, plan badge."""
    on = provider_info()["vision_available"]
    st.markdown(
        """
<div class="pip-top">
  <div class="pip-brand">
    <div class="pip-logo">P</div>
    <div>
      <div class="nm">Protocol Intelligence Platform</div>
      <div class="tag">Enterprise Document Extraction</div>
    </div>
  </div>
  <div class="divider"></div>
  <span class="pip-crumb">Extraction · <b>New document</b></span>
  <div class="spacer"></div>
  <span class="pip-plan">Enterprise</span>
</div>""",
        unsafe_allow_html=True,
    )
    if not on:
        st.markdown(
            '<div class="pip-note">Vision is not enabled. Text coverage still completes, but '
            "<b>diagrams cannot be interpreted and scanned pages cannot be read</b> — those "
            "regions are routed to the review queue. Set <code>OLLAMA_API_KEY</code> in "
            "<code>.env</code> to enable it.</div>",
            unsafe_allow_html=True,
        )


def _hero() -> None:
    """Pre-upload landing: a capability panel, the way an enterprise console
    presents a workspace before the first job runs."""
    features = [
        ("◑", "Per-page coverage engine",
         "Every element the PDF declares is accounted for, or flagged — never silently dropped."),
        ("⧉", "Region-level provenance",
         "Each block traces to a page, bounding box, extracting agent and confidence score."),
        ("◫", "Multimodal escalation",
         "Scanned pages, borderless tables and vector flowcharts are routed to a vision model."),
        ("⤓", "Structured export",
         "Markdown, JSON, per-section PDFs, per-table PDFs/CSV, and a full ZIP package."),
    ]
    cards = "".join(
        f"""<div class="pip-feat">
              <div class="ic">{ic}</div>
              <div><div class="ft">{t}</div><div class="fd">{d}</div></div>
            </div>"""
        for ic, t, d in features
    )
    cats = "".join(
        f'<span class="pip-chip">{c}</span>'
        for c in ["Text &amp; tables", "Images", "Diagrams &amp; flowcharts",
                  "Captions", "Index / TOC", "Metadata"]
    )
    st.markdown(
        f"""
<div class="pip-hero">
  <div class="pip-hero-h">Upload a document to begin</div>
  <div class="pip-hero-s">
    Native, scanned, image-only or hybrid PDFs — clinical protocols, SAPs, IBs, CRFs and
    literature. Each page is classified, segmented and extracted by a dedicated agent, then
    validated to complete coverage.
  </div>
  <div class="pip-feats">{cards}</div>
  <div class="pip-sec" style="margin:18px 0 7px;">Categories extracted separately</div>
  <div class="pip-chips">{cats}</div>
</div>""",
        unsafe_allow_html=True,
    )


# ========================================================================= run
def _strip(active: str) -> str:
    done, cells = True, []
    for key, label in STAGES:
        if key == active or (active and active.startswith(key)):
            state, done = "on", False
        else:
            state = "ok" if done else ""
        cells.append(f'<div class="pip-stage {state}">{label}</div>')
    return f'<div class="pip-strip">{"".join(cells)}</div>'


def _run(uploaded) -> None:
    data = uploaded.read()
    st.session_state.pop("pip_result", None)

    strip = st.empty()
    bar = st.progress(0.0, text="starting…")

    def on_progress(stage: str, frac: float) -> None:
        key = stage.split("—")[-1].strip() if "—" in stage else stage
        key = key.split(":")[-1].strip()
        strip.markdown(_strip(key), unsafe_allow_html=True)
        bar.progress(min(1.0, frac), text=stage)

    try:
        result = extract_pdf(data, uploaded.name, on_progress)
    except Exception as e:
        bar.empty()
        strip.empty()
        st.error(f"Extraction failed — {type(e).__name__}: {e}")
        return

    strip.empty()
    bar.empty()
    st.session_state["pip_result"] = result


# ================================================================ result head
def _result_head(r: ExtractionResult) -> None:
    counts = r.category_counts()
    regions = sum(len(p.regions) for p in r.pages)
    vision = sum(1 for p in r.pages for x in p.regions if x.escalated)

    chips = (
        f'<span class="pip-chip"><b>{r.document_type or "unknown"}</b></span>'
        f'<span class="pip-chip">{r.source_quality or "unknown"}</span>'
        + "".join(
            f'<span class="pip-chip">{CATEGORY_LABEL.get(k, k)} <b>{v}</b></span>'
            for k, v in sorted(counts.items())
        )
        + (f'<span class="pip-chip k">{vision} vision-escalated</span>' if vision else "")
    )
    tiles = [
        ("Confidence", f"{r.confidence:.0f}%", False),
        ("Pages", str(r.page_count), False),
        ("Regions", str(regions), False),
        ("Review", str(r.review_count), r.review_count > 0),
    ]
    tile_html = "".join(
        f'<div class="pip-tile {"alert" if alert else ""}">'
        f'<div class="l">{lab}</div><div class="v">{val}</div></div>'
        for lab, val, alert in tiles
    )

    st.markdown(
        f"""
<div class="pip-head">
  {pip_theme.ring(r.coverage)}
  <div class="pip-meta">
    <div class="name">{r.filename}</div>
    <div class="pip-chips">{chips}</div>
  </div>
  <div class="pip-tiles">{tile_html}</div>
</div>""",
        unsafe_allow_html=True,
    )


# =================================================================== workspace
def _workspace(r: ExtractionResult) -> None:
    window = 0
    if len(r.pages) > MAX_EMBEDDED_PAGES:
        n = (len(r.pages) + MAX_EMBEDDED_PAGES - 1) // MAX_EMBEDDED_PAGES
        w = st.selectbox(
            "Page range",
            range(n),
            format_func=lambda i: (
                f"Pages {i * MAX_EMBEDDED_PAGES + 1}–"
                f"{min((i + 1) * MAX_EMBEDDED_PAGES, len(r.pages))}"
            ),
        )
        window = w * MAX_EMBEDDED_PAGES

    html, embedded_all = workspace_html(r, window_start=window, height=940)
    components.html(html, height=955, scrolling=False)

    st.markdown(
        '<div class="pip-prov">'
        "<b>Left</b> drag to pan · scroll to zoom · ⟳ rotate · ◫ overlay · ◑ colour by "
        "status/category · click a region to inspect it.&nbsp;&nbsp; "
        "<b>Right</b> Markdown / Text / JSON / Tables / Images / Regions, per page or "
        "whole document.&nbsp;&nbsp; <span class='pip-vis'>◆</span> = escalated to vision."
        "</div>",
        unsafe_allow_html=True,
    )
    if not embedded_all:
        st.markdown(
            f'<div class="pip-note">This document has <b>{len(r.pages)} pages</b>, so it loads '
            f"{MAX_EMBEDDED_PAGES} at a time — embedding every page raster at once would put "
            "tens of megabytes into the browser. Use <b>Page range</b> to move between blocks; "
            "the <i>Whole document</i> scope still covers all pages.</div>",
            unsafe_allow_html=True,
        )


# ==================================================================== segments
def _segments(r: ExtractionResult) -> None:
    if not r.index:
        st.markdown(
            '<div class="pip-empty">No index or heading structure found, '
            "so no segments could be derived.</div>",
            unsafe_allow_html=True,
        )
        return

    st.markdown('<div class="pip-sec">Document structure</div>', unsafe_allow_html=True)
    rows = "".join(
        f'<div style="padding:7px 0;border-bottom:1px solid #e4e7ec;font-size:13px;'
        f'color:#101828;padding-left:{(e["level"] - 1) * 22}px;">'
        f'{"<b>" if e["level"] == 1 else ""}{e["title"]}{"</b>" if e["level"] == 1 else ""}'
        f'<span style="float:right;color:#8b96a5;font-size:11.5px;'
        f'font-family:ui-monospace,Menlo,monospace;">'
        f'{"p." + str(e["page"]) if e.get("page") else ""}</span></div>'
        for e in r.index
    )
    st.markdown(f'<div class="pip-card">{rows}</div>', unsafe_allow_html=True)
    st.markdown(
        f'<div class="pip-prov">{len(r.index)} entries · source '
        f'<b>{r.index[0]["source"]}</b> · each level-1 section is downloadable as its own '
        "PDF from the <b>Export</b> tab.</div>",
        unsafe_allow_html=True,
    )


# ====================================================================== tables
def _tables(r: ExtractionResult) -> None:
    tables = [(p, x) for p in r.pages for x in p.regions if x.kind == "table"]
    if not tables:
        st.markdown('<div class="pip-empty">No tables detected.</div>', unsafe_allow_html=True)
        return

    n_vis = sum(1 for _, x in tables if x.escalated)
    n_con = sum(1 for _, x in tables if x.table_continues)
    st.markdown(
        f'<div class="pip-prov"><b>{len(tables)}</b> tables · '
        f"<b>{len(tables) - n_vis}</b> from ruling lines · "
        f"<b>{n_vis}</b> borderless, reconstructed by the vision model from their caption"
        + (f" · <b>{n_con}</b> multi-page continuation" if n_con else "")
        + "</div>",
        unsafe_allow_html=True,
    )
    st.write("")

    for p, reg in tables:
        src = "vision · borderless" if reg.escalated else "ruling lines"
        cont = " · continuation" if reg.table_continues else ""
        with st.expander(
            f"Page {p.number}  ·  {reg.table_rows}×{reg.table_cols}  ·  "
            f"{reg.confidence:.0f}%  ·  {src}{cont}",
            expanded=True,
        ):
            components.html(
                table_html(
                    reg.table_grid,
                    caption=(
                        f"{reg.agent} · page {p.number} · "
                        f"bbox [{', '.join(f'{v:.3f}' for v in reg.bbox)}]"
                    ),
                    max_height=430,
                    dark=False,
                ),
                height=min(500, 130 + 30 * (reg.table_rows + 1)),
                scrolling=False,
            )

            base = f"page{p.number:03d}_table_{reg.id[:8]}"
            c = st.columns(5)
            if reg.table_markdown:
                c[0].download_button(
                    "Markdown", reg.table_markdown, f"{base}.md", "text/markdown",
                    key=f"md_{reg.id}", use_container_width=True,
                )
            c[1].download_button(
                "JSON",
                table_json(
                    reg.table_grid, page=p.number, region_id=reg.id, agent=reg.agent,
                    confidence=reg.confidence, bbox=reg.bbox, escalated=reg.escalated,
                    continues=reg.table_continues,
                ),
                f"{base}.json", "application/json",
                key=f"js_{reg.id}", use_container_width=True,
            )
            try:
                c[2].download_button(
                    "PDF",
                    table_pdf(
                        reg.table_grid,
                        title=f"Table — page {p.number}",
                        subtitle=(
                            f"{reg.table_rows}×{reg.table_cols} · {reg.agent} · "
                            f"{reg.confidence:.0f}% confidence"
                        ),
                    ),
                    f"{base}.pdf", "application/pdf",
                    key=f"pd_{reg.id}", use_container_width=True,
                )
            except Exception as e:
                c[2].caption(f"PDF failed: {e}")
            if reg.table_csv:
                c[3].download_button(
                    "CSV", reg.table_csv, f"{base}.csv", "text/csv",
                    key=f"cs_{reg.id}", use_container_width=True,
                )
            if reg.table_html:
                c[4].download_button(
                    "HTML", reg.table_html, f"{base}.html", "text/html",
                    key=f"ht_{reg.id}", use_container_width=True,
                )


# ===================================================================== visuals
def _visuals(r: ExtractionResult) -> None:
    vis = [(p, x) for p in r.pages for x in p.regions if x.category in ("visual", "diagram")]
    caps = [(p, x) for p in r.pages for x in p.regions if x.category == "caption"]

    if not vis and not caps:
        st.markdown(
            '<div class="pip-empty">No images, diagrams or captions detected.</div>',
            unsafe_allow_html=True,
        )
        return

    if vis:
        st.markdown(
            f'<div class="pip-sec">Images &amp; diagrams — {len(vis)}</div>',
            unsafe_allow_html=True,
        )
    for p, reg in vis:
        graph = reg.graph or {}
        nodes, edges = graph.get("nodes", []), graph.get("edges", [])
        badge = (
            f'<span class="pip-chip k">graph · {len(nodes)} nodes · {len(edges)} edges</span>'
            if nodes else ""
        )
        st.markdown(
            f"""
<div class="pip-card">
  <div class="t">Page {p.number} · {reg.kind} {badge}</div>
  <div class="s">{reg.agent} · {reg.confidence:.0f}% ·
       bbox [{', '.join(f'{v:.3f}' for v in reg.bbox)}]</div>
  <div class="b">{reg.description or "<i>stored, not interpreted — no vision model available</i>"}</div>
</div>""",
            unsafe_allow_html=True,
        )
        if nodes:
            # A flowchart as a graph is what makes a CONSORT diagram queryable
            # rather than just a picture.
            lines = ["flowchart TD"]
            for n in nodes:
                lines.append(f'    {n.get("id")}["{str(n.get("label", "")).replace(chr(34), "'")}"]')
            for e in edges:
                lbl = str(e.get("label") or "").replace('"', "'")
                arrow = f'-- "{lbl}" -->' if lbl else "-->"
                lines.append(f'    {e.get("from")} {arrow} {e.get("to")}')
            with st.expander("Mermaid graph", expanded=False):
                st.code("\n".join(lines), language="mermaid")

    if caps:
        st.markdown(
            f'<div class="pip-sec" style="margin-top:16px;">Captions — {len(caps)}</div>',
            unsafe_allow_html=True,
        )
        rows = "".join(
            f'<div style="padding:7px 0;border-bottom:1px solid #e4e7ec;font-size:12.5px;'
            f'color:#475467;"><b style="color:#8b96a5;font-family:ui-monospace,Menlo,monospace;'
            f'font-size:11px;">p{p.number}</b>&nbsp;&nbsp;{x.text or "—"}</div>'
            for p, x in caps
        )
        st.markdown(f'<div class="pip-card">{rows}</div>', unsafe_allow_html=True)


# ======================================================================= index
def _index(r: ExtractionResult) -> None:
    st.markdown(
        '<div class="pip-prov">The index / TOC is extracted as its own category, '
        "separate from body text.</div>",
        unsafe_allow_html=True,
    )
    if not r.index:
        st.markdown(
            '<div class="pip-empty">No table of contents, bookmarks or heading tree found.</div>',
            unsafe_allow_html=True,
        )
        return
    st.write("")
    st.dataframe(
        [
            {"Level": e["level"], "Title": e["title"], "Page": e.get("page"),
             "Source": e["source"]}
            for e in r.index
        ],
        use_container_width=True,
        hide_index=True,
    )


# ===================================================================== exports
def _exports(r: ExtractionResult) -> None:
    z = next((e for e in r.exports if e.fmt == "zip"), None)
    if z:
        st.markdown('<div class="pip-sec">Complete package</div>', unsafe_allow_html=True)
        st.download_button(
            f"Download everything  ·  ZIP  ·  {z.size_bytes / 1024:.0f} KB",
            z.data, z.filename, "application/zip",
            type="primary", use_container_width=True,
        )
        st.markdown(
            '<div class="pip-prov">Markdown · JSON · segment PDFs · table CSVs · '
            "figures · coverage report</div>",
            unsafe_allow_html=True,
        )
        st.divider()

    groups = [
        ("markdown", "Markdown", "text/markdown"),
        ("json", "JSON — full provenance", "application/json"),
        ("segment_pdf", "Segment PDFs — one per section", "application/pdf"),
        ("csv", "Table CSVs", "text/csv"),
    ]
    for fmt, title, mime in groups:
        items = [e for e in r.exports if e.fmt == fmt]
        if not items:
            continue
        st.markdown(
            f'<div class="pip-sec">{title} — {len(items)} file(s)</div>',
            unsafe_allow_html=True,
        )
        cols = st.columns(3)
        for i, e in enumerate(items):
            cols[i % 3].download_button(
                f"{e.filename}  ({e.size_bytes / 1024:.1f} KB)",
                e.data, e.filename, mime,
                key=f"ex_{e.fmt}_{e.filename}", use_container_width=True,
            )
        st.write("")

    md = next((e for e in r.exports if e.fmt == "markdown"), None)
    if md:
        with st.expander("Preview Markdown"):
            st.code(md.data.decode("utf-8")[:9000], language="markdown")


# ========================================================================== qa
def _qa(r: ExtractionResult) -> None:
    st.markdown('<div class="pip-sec">Per-page coverage</div>', unsafe_allow_html=True)
    st.dataframe(
        [
            {
                "Page": p.number,
                "Kind": p.kind,
                "Coverage %": round(p.coverage, 2),
                "Confidence %": round(p.confidence, 1),
                "Regions": len(p.regions),
                "Text %": p.coverage_detail.get("text"),
                "Tables %": p.coverage_detail.get("tables"),
                "Images %": p.coverage_detail.get("images"),
                "Orphans recovered": p.coverage_detail.get("orphans_recovered", 0),
            }
            for p in r.pages
        ],
        use_container_width=True,
        hide_index=True,
    )

    issues = (r.qa or {}).get("issues", [])
    st.markdown(
        f'<div class="pip-sec" style="margin-top:16px;">Quality assurance — '
        f"{len(issues)} issue(s)</div>",
        unsafe_allow_html=True,
    )
    if not issues:
        st.markdown(
            '<div class="pip-empty" style="color:#16a34a;background:#f0fdf4;'
            'border-color:#bbf7d0;">No duplicates, orphan captions, failed regions '
            "or coverage gaps.</div>",
            unsafe_allow_html=True,
        )
    else:
        st.dataframe(issues, use_container_width=True, hide_index=True)

    if r.metadata:
        st.markdown(
            '<div class="pip-sec" style="margin-top:16px;">Document metadata</div>',
            unsafe_allow_html=True,
        )
        st.dataframe(
            [{"Field": k.replace("_", " ").title(), "Value": v}
             for k, v in r.metadata.items() if v],
            use_container_width=True,
            hide_index=True,
        )
