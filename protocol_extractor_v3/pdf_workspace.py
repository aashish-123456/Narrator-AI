"""The extraction workspace: split-pane PDF viewer + results panel.

Modelled on LlamaParse / Unstructured: the document on the left with a real page
toolbar, the extracted output on the right behind format tabs (Markdown, Text,
JSON, Tables, Images), with copy buttons.

Everything -- page navigation, zoom, rotation, tab switching, region selection --
happens in the browser. A Streamlit rerun to turn a page would make the whole
thing feel broken, so all pages ship to the client up front.

That does mean the page rasters are embedded as data URIs, which is only
affordable up to a point. `MAX_EMBEDDED_PAGES` caps it; past that we render a
window around the current page and let Streamlit drive navigation. A 461-page
document at full quality would be ~40 MB of base64 in the DOM, which no browser
enjoys.
"""
from __future__ import annotations

import base64
import io
import json

import text_sanitize
from pip_bridge import ExtractionResult, PageView, render_page_plain, visible_tables
from table_render import table_fragment

MAX_EMBEDDED_PAGES = 40

CAT_STYLE = {
    "text_table": {"stroke": "#3b82f6", "fill": "rgba(59,130,246,0.12)", "label": "Text / Table"},
    "visual":     {"stroke": "#f59e0b", "fill": "rgba(245,158,11,0.14)", "label": "Image"},
    "diagram":    {"stroke": "#8b5cf6", "fill": "rgba(139,92,246,0.14)", "label": "Diagram"},
    "caption":    {"stroke": "#14b8a6", "fill": "rgba(20,184,166,0.14)", "label": "Caption"},
    "index":      {"stroke": "#ec4899", "fill": "rgba(236,72,153,0.12)", "label": "Index / TOC"},
}
STAT_STYLE = {
    "extracted":        {"stroke": "#22c55e", "fill": "rgba(34,197,94,0.12)",  "label": "Extracted"},
    "needs_review":     {"stroke": "#eab308", "fill": "rgba(234,179,8,0.15)",  "label": "Needs review"},
    "needs_validation": {"stroke": "#eab308", "fill": "rgba(234,179,8,0.15)",  "label": "Validating"},
    "failed":           {"stroke": "#ef4444", "fill": "rgba(239,68,68,0.15)",  "label": "Failed"},
    "processing":       {"stroke": "#3b82f6", "fill": "rgba(59,130,246,0.15)", "label": "Processing"},
    "pending":          {"stroke": "#94a3b8", "fill": "rgba(148,163,184,0.10)", "label": "Pending"},
}


def _covered_by_table(page) -> set:
    """IDs of non-table regions whose centre falls inside a table region's box.

    A recovered borderless table is stored as its own TABLE region over the same
    pixels the classifier had read as loose text; without this, the Markdown/Text
    panes would show both the reconstructed table AND the original one-value-per-
    line stream. The table wins.
    """
    boxes = [r.bbox for r in page.regions if r.kind == "table" and r.table_grid]
    if not boxes:
        return set()
    hit = set()
    for r in page.regions:
        if r.kind == "table":
            continue
        cx = (r.bbox[0] + r.bbox[2]) / 2
        cy = (r.bbox[1] + r.bbox[3]) / 2
        for b in boxes:
            if b[0] - 0.02 <= cx <= b[2] + 0.02 and b[1] - 0.005 <= cy <= b[3] + 0.005:
                hit.add(r.id); break
    return hit


def _encode_jpeg(img, quality: int = 80) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality, optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def _page_image(pdf_bytes: bytes, page: PageView, dpi: int) -> str:
    return _encode_jpeg(render_page_plain(pdf_bytes, page, dpi=dpi))


def _crop_datauri(page_img, bbox) -> str:
    """Crop a region out of the already-rendered page image, as a JPEG data URI.

    Lets the Markdown preview embed the *actual* extracted figure/diagram inline
    (not just a text description), pulled straight from the page pixels the region
    was detected on. Returns "" if the box is degenerate so the caller falls back
    to text.
    """
    try:
        w, h = page_img.size
        x0, y0, x1, y1 = bbox
        box = (max(0, int(x0 * w)), max(0, int(y0 * h)),
               min(w, int(x1 * w)), min(h, int(y1 * h)))
        if box[2] - box[0] < 4 or box[3] - box[1] < 4:
            return ""
        return "data:image/jpeg;base64," + _encode_jpeg(page_img.crop(box), quality=82)
    except Exception:
        return ""


def _page_markdown(page: PageView, page_img=None) -> str:
    """Reassemble one page's extracted content in reading order.

    Interleaves, in the page's reading order: prose, tables (as Markdown tables),
    and figures/diagrams as an inline image crop followed by their caption /
    description -- so the Markdown preview reads as the whole document, images and
    captions included, not just the text.
    """
    covered = _covered_by_table(page)
    vis_ids = {r.id for r in visible_tables(page.regions)}
    out = []
    for r in sorted(page.regions, key=lambda x: x.reading_order):
        if r.kind == "table" and r.id not in vis_ids:
            continue  # a nested header/body sub-detection -> only the whole table shows
        if r.kind != "table" and r.id in covered:
            continue  # its text is already inside a recovered/real table -> no dupe
        if r.table_grid and (r.table_grid.get("rows") or r.table_grid.get("headers")):
            # Rebuild from the structured grid rather than trusting the stored
            # markdown string. Documents extracted before the line-break fix have
            # cells whose newlines were replaced by spaces, so their stored
            # markdown reads as one run-on paragraph; the grid still holds the
            # real structure, so re-rendering it repairs old extractions too.
            out.append(
                text_sanitize.grid_to_markdown(
                    r.table_grid.get("headers") or [], r.table_grid.get("rows") or []
                )
            )
        elif r.category in ("visual", "diagram"):
            # Embed the real image crop, then its caption/description beneath it.
            parts = []
            uri = _crop_datauri(page_img, r.bbox) if page_img is not None else ""
            if uri:
                parts.append(f"![{r.kind}]({uri})")
            desc = (r.description or "").strip()
            if r.graph and r.graph.get("nodes"):
                n = len(r.graph["nodes"]); e = len(r.graph.get("edges", []))
                desc = (desc + f"  \n*(diagram — {n} nodes, {e} edges)*").strip()
            if desc:
                parts.append(f"*{desc}*")
            if not parts:
                parts.append(f"**[{r.kind}]**")
            out.append("\n".join(parts))
        elif r.table_markdown:
            out.append(r.table_markdown)
        elif r.category == "caption" and r.text:
            # A linked caption reads as a caption, not body prose.
            out.append(f"*{r.text.strip()}*")
        elif r.description:
            out.append(f"*{r.description}*")
        elif r.text:
            out.append(r.text)
    return "\n\n".join(x for x in out if x.strip())


def _page_text(page: PageView) -> str:
    covered = _covered_by_table(page)
    vis_ids = {r.id for r in visible_tables(page.regions)}
    out = []
    for r in sorted(page.regions, key=lambda x: x.reading_order):
        if r.kind == "table" and r.id not in vis_ids:
            continue
        if r.kind != "table" and r.id in covered:
            continue
        if r.text:
            out.append(r.text)
        elif r.table_csv:
            out.append(r.table_csv)
        elif r.description:
            out.append(r.description)
    return "\n\n".join(out)


def _page_json(page: PageView) -> dict:
    return {
        "page": page.number,
        "kind": page.kind,
        "coverage_pct": round(page.coverage, 2),
        "confidence": round(page.confidence, 1),
        "coverage_detail": page.coverage_detail,
        "regions": [
            {
                "id": r.id[:8],
                "category": r.category,
                "kind": r.kind,
                "status": r.status,
                "reading_order": i,
                "provenance": {
                    "page": page.number,
                    "bbox": [round(v, 4) for v in r.bbox],
                    "agent": r.agent,
                    "confidence": round(r.confidence, 1),
                    "escalated_to_vision": r.escalated,
                },
                **({"text": r.text} if r.text else {}),
                **({"table": {"rows": r.table_rows, "cols": r.table_cols,
                              "grid": r.table_grid}} if r.table_grid else {}),
                **({"figure": {"description": r.description,
                               "graph": r.graph}} if r.description or r.graph else {}),
            }
            for i, r in enumerate(sorted(page.regions, key=lambda x: x.reading_order))
        ],
    }


def _payload(r: ExtractionResult, pages: list[PageView], dpi: int) -> list[dict]:
    out = []
    for p in pages:
        # Render the page once and reuse it for both the canvas image and the
        # inline figure crops the Markdown pane embeds.
        pimg = render_page_plain(r.pdf_bytes, p, dpi=dpi)
        regs = []
        for reg in sorted(p.regions, key=lambda x: x.reading_order):
            if reg.table_grid:
                body, tbl = "", table_fragment(reg.table_grid, max_height=260)
                snip = f"{reg.table_rows}×{reg.table_cols} table"
            elif reg.graph and reg.graph.get("nodes"):
                n = len(reg.graph["nodes"]); e = len(reg.graph.get("edges", []))
                body = f"{reg.description or ''}\n\nGraph: {n} nodes, {e} edges."
                tbl, snip = "", body.strip()
            else:
                body = reg.description or reg.text or ""
                tbl, snip = "", body
            regs.append({
                "id": reg.id[:8], "cat": reg.category, "kind": reg.kind,
                "status": reg.status, "bbox": [round(v, 5) for v in reg.bbox],
                "conf": round(reg.confidence, 1), "agent": reg.agent,
                "esc": bool(reg.escalated), "notes": reg.notes or "",
                "body": body[:2600], "table": tbl, "snip": snip[:130],
            })

        tables = [
            {"title": f"Page {p.number} · {x.table_rows}×{x.table_cols}"
                      + (" · borderless (vision)" if x.escalated else " · ruled")
                      + (" · continuation" if x.table_continues else ""),
             "html": table_fragment(x.table_grid, max_height=320)}
            for x in visible_tables(p.regions) if x.table_grid
        ]
        figures = [
            {"title": f"Page {p.number} · {x.kind} · {x.confidence:.0f}%",
             "desc": x.description or "(stored, not interpreted)",
             "graph": x.graph or None}
            for x in p.regions if x.category in ("visual", "diagram")
        ]

        out.append({
            "n": p.number,
            "kind": p.kind,
            "cov": round(p.coverage, 1),
            "conf": round(p.confidence, 1),
            "img": _encode_jpeg(pimg),
            "regions": regs,
            "md": _page_markdown(p, pimg),
            "txt": _page_text(p),
            "json": json.dumps(_page_json(p), indent=2, ensure_ascii=False),
            "tables": tables,
            "figures": figures,
        })
    return out


def workspace_html(r: ExtractionResult, *, window_start: int = 0,
                   height: int = 860) -> tuple[str, bool]:
    """-> (html, embedded_all_pages)

    When the document is short enough, every page ships to the browser and page
    navigation is instant. When it is not, only a window ships and Streamlit
    keeps control of navigation -- the honest trade rather than hanging the tab.
    """
    all_pages = len(r.pages) <= MAX_EMBEDDED_PAGES
    if all_pages:
        pages, dpi = r.pages, 130
    else:
        pages = r.pages[window_start:window_start + MAX_EMBEDDED_PAGES]
        dpi = 110

    doc_md = ""
    for e in r.exports:
        if e.fmt == "markdown":
            doc_md = e.data.decode("utf-8", "replace")
            break

    payload = _payload(r, pages, dpi)

    html = (
        _TPL.replace("__PAGES__", json.dumps(payload))
        .replace("__CAT__", json.dumps(CAT_STYLE))
        .replace("__STAT__", json.dumps(STAT_STYLE))
        .replace("__DOCMD__", json.dumps(doc_md))
        .replace("__TOTAL__", str(len(r.pages)))
        .replace("__OFFSET__", str(window_start))
        .replace("__FILENAME__", json.dumps(r.filename))
        .replace("__COV__", f"{r.coverage:.1f}")
        .replace("__H__", str(height))
    )
    return html, all_pages


_TPL = r"""
<style>
  /* Light, document-first theme. The extracted Markdown should read like a
     document you would hand to someone -- not like a terminal dump. */
  :root{--bg:#ffffff;--soft:#f6f7f9;--line:#e3e6ea;--line2:#d0d5db;
        --txt:#111418;--muted:#69707a;--accent:#4f46e5;--stage:#eef0f3;}
  *{box-sizing:border-box;}
  .ws{display:grid;grid-template-columns:1fr 1fr;height:__H__px;background:var(--bg);
      color:var(--txt);border:1px solid var(--line);border-radius:10px;overflow:hidden;
      font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;}

  /* ---------- left: document ---------- */
  /* min-height:0 on every flex/grid child in this column chain is what makes the
     panes scroll INTERNALLY. Without it a grid item defaults to min-height:auto,
     so a long regions list expands its pane past the grid track instead of
     scrolling -- which scrolled the whole workspace and slid the page image out
     of view. */
  .doc{display:flex;flex-direction:column;border-right:1px solid var(--line);
       min-width:0;min-height:0;overflow:hidden;}
  .tb{display:flex;align-items:center;gap:2px;padding:8px 10px;background:#fbfcfd;
      border-bottom:1px solid var(--line);flex-wrap:wrap;}
  .tb button{background:transparent;border:0;color:#3f4453;cursor:pointer;
             padding:6px 9px;border-radius:8px;font-size:14px;line-height:1;transition:background .12s;}
  .tb button:hover:not(:disabled){background:#eef0f4;color:#111418;}
  .tb button:disabled{opacity:.28;cursor:default;}
  .tb .sep{width:1px;height:16px;background:var(--line);margin:0 7px;}
  .pgbox{display:flex;align-items:center;gap:6px;font-size:13px;color:var(--muted);}
  .pgbox input{width:46px;background:var(--bg);border:1px solid var(--line2);color:var(--txt);
               border-radius:6px;padding:5px 6px;font-size:13px;text-align:center;
               font-variant-numeric:tabular-nums;}
  .pgbox b{color:var(--txt);font-weight:500;}
  .zl{font-size:13px;color:var(--txt);min-width:44px;text-align:center;
      font-variant-numeric:tabular-nums;}
  .stage{flex:1;min-height:0;position:relative;overflow:hidden;background:var(--stage);}
  canvas{display:block;cursor:grab;}
  canvas.drag{cursor:grabbing;}
  .lg{position:absolute;bottom:9px;left:9px;display:flex;gap:8px;flex-wrap:wrap;
      background:rgba(255,255,255,.95);border:1px solid var(--line);border-radius:7px;
      padding:6px 9px;font-size:10.5px;backdrop-filter:blur(6px);max-width:88%;
      box-shadow:0 1px 3px rgba(0,0,0,.07);}
  .lg span{display:flex;align-items:center;gap:4px;color:var(--muted);}
  .sw{width:9px;height:9px;border-radius:2px;border:1.5px solid;}

  /* ---------- right: results ---------- */
  .res{display:flex;flex-direction:column;min-width:0;min-height:0;overflow:hidden;
       background:var(--bg);}
  .tabs{display:flex;align-items:center;gap:3px;padding:8px 10px;
        border-bottom:1px solid var(--line);background:#fbfcfd;flex-wrap:wrap;}
  .tab{background:transparent;border:0;color:#69707a;cursor:pointer;font-size:13px;
       padding:6px 13px;border-radius:8px;font-weight:520;transition:background .12s,color .12s;}
  .tab:hover{background:#eef0f4;color:#111418;}
  .tab.on{background:#eef0fe;color:var(--accent);font-weight:650;}
  .spacer{flex:1;}
  .rnav{display:flex;align-items:center;gap:4px;font-size:12px;color:var(--muted);}
  .rnav button{background:transparent;border:0;color:#3f4453;cursor:pointer;
               padding:5px 7px;border-radius:7px;font-size:13px;transition:background .12s;}
  .rnav button:hover:not(:disabled){background:#eef0f4;}
  .rnav button:disabled{opacity:.28;cursor:default;}
  .scope{background:var(--bg);border:1px solid var(--line2);color:var(--txt);
         border-radius:8px;font-size:12px;padding:6px 8px;font-weight:520;}
  .cp{background:var(--bg);border:1px solid var(--line2);color:#3f4453;cursor:pointer;
      border-radius:8px;padding:6px 12px;font-size:12px;font-weight:550;transition:.12s;}
  .cp:hover{color:var(--accent);border-color:var(--accent);background:#f7f7ff;}
  .pane{flex:1;min-height:0;overflow-y:auto;overflow-x:hidden;
        padding:26px 30px;background:var(--bg);
        /* keep a visible gutter so the scrollbar never sits over the text */
        scrollbar-gutter:stable;}

  pre.out{margin:0;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;
          line-height:1.65;color:#2b3138;white-space:pre-wrap;word-break:break-word;
          background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:14px;}

  /* The Markdown pane is a rendered document, not a code listing. */
  .md{max-width:none;}
  /* Inline figure crops embedded straight from the page pixels. */
  .md .mdfig{margin:14px 0 16px;text-align:center;}
  .md .mdfig img{max-width:100%;height:auto;border:1px solid var(--line);border-radius:9px;
                 box-shadow:0 1px 4px rgba(0,0,0,.07);}
  .md em, .md i{color:#4b5563;}
  .md h1{font-size:29px;font-weight:700;line-height:1.25;margin:4px 0 18px;
         letter-spacing:-.01em;color:#0b0e12;}
  .md h2{font-size:22px;font-weight:700;line-height:1.3;margin:30px 0 13px;
         letter-spacing:-.005em;color:#0b0e12;}
  .md h3{font-size:17px;font-weight:600;line-height:1.35;margin:24px 0 10px;color:#0b0e12;}
  .md p{margin:0 0 13px;font-size:14.5px;line-height:1.72;color:#2b3138;}
  .md ul{margin:0 0 13px;padding-left:22px;}
  .md li{font-size:14.5px;line-height:1.7;color:#2b3138;margin-bottom:4px;}
  .md code{background:var(--soft);border:1px solid var(--line);padding:1px 5px;
           border-radius:4px;font-size:13px;
           font-family:ui-monospace,SFMono-Regular,Menlo,monospace;}
  .md b{font-weight:650;color:#0b0e12;}
  /* A table inside the markdown flow is not just prose with pipes -- it is a
     distinct artifact an agent reconstructed, so it gets a card and a badge.
     That also makes it obvious at a glance which parts of a page were parsed as
     tables and which as text, which is the first thing anyone checks. */
  .tblcard{position:relative;background:#f7f7fe;border:1px solid #ddddf5;
           border-radius:10px;padding:14px;margin:18px 0 24px;}
  .tblbadge{position:absolute;top:-9px;right:12px;background:#eeeefb;color:#4f46e5;
            border:1px solid #ddddf5;border-radius:5px;font-size:9.5px;font-weight:700;
            letter-spacing:.09em;padding:2px 7px;}
  .tblcard table{border-collapse:separate;border-spacing:0;width:100%;margin:0;
                 font-size:13.5px;border:1px solid #ddddf5;border-radius:8px;
                 overflow:hidden;background:#fff;}
  .tblcard thead th{background:#f0f0fb;padding:13px 16px;text-align:left;font-weight:650;
                    color:#1b1b3a;border-bottom:1px solid #ddddf5;vertical-align:top;
                    font-size:13.5px;}
  .tblcard td{padding:13px 16px;border-bottom:1px solid #ececf7;vertical-align:top;
              color:#2b3138;line-height:1.6;}
  .tblcard tbody tr:last-child td{border-bottom:0;}
  .tblcard tbody tr:hover{background:#fbfbff;}
  .tblcard td.num,.tblcard th.num{text-align:right;font-variant-numeric:tabular-nums;
              font-family:ui-monospace,SFMono-Regular,Menlo,monospace;white-space:nowrap;}

  .blk{margin-bottom:24px;}
  .blk h5{margin:0 0 8px;font-size:12px;color:var(--muted);font-weight:600;
          text-transform:uppercase;letter-spacing:.05em;}
  .figc{background:var(--bg);border:1px solid var(--line);border-radius:9px;padding:14px;
        margin-bottom:13px;}
  .figc .t{font-size:12px;color:var(--muted);margin-bottom:6px;font-weight:500;}
  .figc .d{font-size:13.5px;line-height:1.6;color:#2b3138;}
  .figc pre{margin:10px 0 0;background:var(--soft);border:1px solid var(--line);
            border-radius:7px;padding:11px;font-size:12px;overflow:auto;max-height:220px;
            color:#4f46e5;}
  .empty{color:var(--muted);font-size:13px;text-align:center;padding:44px 14px;}

  /* Regions inspector */
  .item{padding:11px 13px;border:1px solid var(--line);border-radius:8px;margin-bottom:8px;
        cursor:pointer;background:var(--bg);}
  .item:hover{border-color:var(--accent);}
  .item.sel{border-color:var(--accent);background:#f8f8ff;}
  .item .top{display:flex;justify-content:space-between;gap:6px;align-items:center;}
  .tag{font-size:10.5px;font-weight:600;padding:2px 7px;border-radius:5px;border:1px solid;}
  .cf{font-size:11.5px;color:var(--muted);font-variant-numeric:tabular-nums;}
  .sn{margin-top:5px;font-size:12.5px;color:var(--muted);overflow:hidden;line-height:1.5;
      display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;}
  .meta{font-size:11px;color:var(--muted);line-height:1.7;margin:9px 0;
        font-family:ui-monospace,Menlo,monospace;}
  .meta b{color:var(--txt);}
  .esc{color:#7c3aed;}

  .ins-tbl{overflow:auto;border:1px solid var(--line2);border-radius:8px;background:var(--bg);}
  .ins-tbl table{border-collapse:collapse;width:100%;font-size:12.5px;color:var(--txt);}
  .ins-tbl th{position:sticky;top:0;background:var(--soft);font-weight:650;font-size:12px;
              padding:10px 13px;border-bottom:1px solid var(--line2);white-space:nowrap;
              text-align:left;}
  .ins-tbl td{padding:10px 13px;border-bottom:1px solid var(--line);line-height:1.5;}
  .ins-tbl td.num{font-variant-numeric:tabular-nums;white-space:nowrap;
                  font-family:ui-monospace,Menlo,monospace;}
  .ins-tbl tbody tr:hover{background:#fafbfc;}
  .ins-tbl tbody tr:last-child td{border-bottom:0;}
</style>

<div class="ws">
  <!-- ============ left: document ============ -->
  <div class="doc">
    <div class="tb">
      <button id="prev" title="Previous page">‹</button>
      <div class="pgbox">
        <input id="pnum" value="1"> <span>of <b id="ptot">__TOTAL__</b></span>
      </div>
      <button id="next" title="Next page">›</button>
      <div class="sep"></div>
      <button id="zo" title="Zoom out">−</button>
      <div class="zl" id="zl">100%</div>
      <button id="zi" title="Zoom in">+</button>
      <button id="rot" title="Rotate 90°">⟳</button>
      <button id="fit" title="Fit to window">⛶</button>
      <div class="sep"></div>
      <button id="tog" title="Toggle region overlay">◫</button>
      <button id="col" title="Colour by status / category">◑</button>
      <div class="spacer"></div>
      <div class="zl" id="pcov" style="min-width:auto;font-size:11.5px;color:#69707a"></div>
    </div>
    <div class="stage" id="stage">
      <canvas id="cv"></canvas>
      <div class="lg" id="lg"></div>
    </div>
  </div>

  <!-- ============ right: results ============ -->
  <div class="res">
    <div class="tabs">
      <button class="tab on" data-t="md">Markdown</button>
      <button class="tab" data-t="txt">Text</button>
      <button class="tab" data-t="json">{ }</button>
      <button class="tab" data-t="tbl">Tables</button>
      <button class="tab" data-t="fig">Images</button>
      <button class="tab" data-t="reg">Regions</button>
      <div class="spacer"></div>
      <div class="rnav">
        <button id="rprev" title="Previous page">‹</button>
        <span><b id="rnum">1</b> of <b id="rtot">__TOTAL__</b></span>
        <button id="rnext" title="Next page">›</button>
      </div>
      <select class="scope" id="scope">
        <option value="page">This page</option>
        <option value="doc">Whole document</option>
      </select>
      <button class="cp" id="copy">Copy</button>
    </div>
    <div class="pane" id="pane"></div>
  </div>
</div>

<script>
(function(){
  const PAGES=__PAGES__, CAT=__CAT__, STAT=__STAT__, DOCMD=__DOCMD__;
  const TOTAL=__TOTAL__, OFFSET=__OFFSET__;
  if(!PAGES.length) return;

  let pi=0, tab='md', scope='page', colourBy='status';
  let scale=1, fitS=1, ox=0, oy=0, rot=0, show=true, sel=null, hov=null;
  let drag=false, lx=0, ly=0;
  const img=new Image();

  const P = ()=>PAGES[pi];
  const styleFor = r => colourBy==='category'
      ? (CAT[r.cat]||CAT.text_table) : (STAT[r.status]||STAT.pending);

  // ---------- canvas ----------
  const stage=document.getElementById('stage'), cv=document.getElementById('cv');
  const ctx=cv.getContext('2d');

  const TOPPAD=14;
  function resize(){ cv.width=stage.clientWidth; cv.height=stage.clientHeight; }
  function dims(){
    // Rotation swaps the axes; fit must be computed on the *displayed* box or a
    // rotated page overflows its pane.
    return (rot%180===0) ? {w:img.width,h:img.height} : {w:img.height,h:img.width};
  }
  function fit(){
    if(!img.width || !cv.width) return;
    const d=dims(), pad=26;
    fitS=Math.min((cv.width-pad)/d.w,(cv.height-pad)/d.h);
    scale=fitS;
    // Horizontally centred, TOP-aligned: the page starts at the top of its pane,
    // level with where the extracted content begins on the right -- not floating
    // in the vertical middle with a void above it.
    ox=(cv.width-d.w*scale)/2; oy=TOPPAD;
    draw();
  }
  /* Anchor the page. When it is smaller than the pane on an axis it is pinned
     (centred horizontally, top-aligned vertically) so it cannot drift; when it
     is larger -- i.e. zoomed in -- it may pan but never past its own edges. This
     runs inside draw(), so zoom/drag/rotate/page-change all funnel through one
     choke point and nothing renders off-anchor. */
  function clamp(){
    if(!img.width || !cv.width) return;
    const d=dims(), w=d.w*scale, h=d.h*scale, m=24;
    if(w<=cv.width)  ox=(cv.width-w)/2;
    else             ox=Math.min(m, Math.max(cv.width-w-m, ox));
    if(h<=cv.height) oy=TOPPAD;
    else             oy=Math.min(TOPPAD, Math.max(cv.height-h-m, oy));
  }
  function draw(){
    ctx.fillStyle='#eef0f3'; ctx.fillRect(0,0,cv.width,cv.height);
    if(!img.width) return;
    clamp();
    const d=dims();
    ctx.save();
    ctx.translate(ox,oy); ctx.scale(scale,scale);
    ctx.translate(d.w/2,d.h/2); ctx.rotate(rot*Math.PI/180);
    ctx.translate(-img.width/2,-img.height/2);

    ctx.shadowColor='rgba(0,0,0,.16)'; ctx.shadowBlur=16; ctx.shadowOffsetY=3;
    ctx.fillStyle='#fff'; ctx.fillRect(0,0,img.width,img.height);
    ctx.shadowColor='transparent';
    ctx.drawImage(img,0,0);

    if(show){
      P().regions.forEach(r=>{
        const s=styleFor(r);
        const x=r.bbox[0]*img.width, y=r.bbox[1]*img.height;
        const w=(r.bbox[2]-r.bbox[0])*img.width, h=(r.bbox[3]-r.bbox[1])*img.height;
        const on=(sel===r.id)||(hov===r.id);
        ctx.fillStyle=s.fill; ctx.fillRect(x,y,w,h);
        ctx.strokeStyle=s.stroke; ctx.lineWidth=(on?3.2:1.5)/scale;
        ctx.strokeRect(x,y,w,h);
      });
    }
    ctx.restore();
    document.getElementById('zl').textContent=Math.round(scale/fitS*100)+'%';
  }
  function hit(mx,my){
    // Invert the full transform (translate -> scale -> rotate) to get page-space.
    const d=dims();
    let px=(mx-ox)/scale-d.w/2, py=(my-oy)/scale-d.h/2;
    const a=-rot*Math.PI/180;
    const rx=px*Math.cos(a)-py*Math.sin(a), ry=px*Math.sin(a)+py*Math.cos(a);
    px=rx+img.width/2; py=ry+img.height/2;
    let best=null,ba=Infinity;
    P().regions.forEach(r=>{
      const x=r.bbox[0]*img.width,y=r.bbox[1]*img.height;
      const w=(r.bbox[2]-r.bbox[0])*img.width,h=(r.bbox[3]-r.bbox[1])*img.height;
      if(px>=x&&px<=x+w&&py>=y&&py<=y+h){ const ar=w*h; if(ar<ba){ba=ar;best=r;} }
    });
    return best;
  }

  // ---------- legend ----------
  function legend(){
    const lg=document.getElementById('lg'); lg.innerHTML='';
    const src=colourBy==='category'?CAT:STAT;
    const have=new Set(P().regions.map(r=>colourBy==='category'?r.cat:r.status));
    Object.entries(src).forEach(([k,v])=>{
      if(!have.has(k)) return;
      const s=document.createElement('span');
      s.innerHTML=`<i class="sw" style="border-color:${v.stroke};background:${v.fill}"></i>${v.label}`;
      lg.appendChild(s);
    });
  }

  // ---------- results ----------
  const esc = s => (s||'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));

  function mdToHtml(md){
    // Deliberately small: headings, bold, code, lists, tables, and the HTML
    // comments the exporter uses for provenance are stripped. A full markdown
    // engine would be a dependency for very little gain here.
    const lines=(md||'').split('\n'); const out=[]; let tbl=[], lst=false;
    const NUM=/^[<>≤≥±~=\-+]?\s*\d[\d,\.]*\s*(%|\(.*\))?$/;
    const flushT=()=>{
      if(!tbl.length) return;
      const rows=tbl.filter(r=>!/^\s*\|?[\s:\-|]+\|?\s*$/.test(r));   // drop |---|---|
      const cells=r=>r.replace(/^\||\|$/g,'').split('|').map(c=>c.trim());
      if(rows.length){
        const h=cells(rows[0]);
        const body=rows.slice(1).map(cells);
        // Alignment is decided per column from the data, not per cell: a column
        // that flip-flops between left and right reads like a rendering bug.
        const num=h.map((_,j)=>{
          const v=body.map(r=>r[j]||'').filter(x=>x);
          return v.length>0 && v.filter(x=>NUM.test(x)).length/v.length>=0.6;
        });
        const cls=j=>num[j]?' class="num"':'';
        // Cells arrive with <br> where a line break belongs (bullets, labels).
        // esc() would show those as literal "<br>" text, so the tag is restored
        // AFTER escaping -- it is the only markup allowed back through, so cell
        // content still cannot inject HTML.
        const cellHtml=v=>esc(v||'').replace(/&lt;br\s*\/?&gt;/gi,'<br>');
        out.push('<div class="tblcard"><span class="tblbadge">TABLE</span><table><thead><tr>'
          + h.map((c,j)=>`<th${cls(j)}>${cellHtml(c)}</th>`).join('')
          + '</tr></thead><tbody>'
          + body.map(r=>'<tr>'+h.map((_,j)=>`<td${cls(j)}>${cellHtml(r[j])}</td>`).join('')+'</tr>').join('')
          + '</tbody></table></div>');
      }
      tbl=[];
    };
    lines.forEach(l=>{
      if(/^\s*<!--/.test(l)) return;            // provenance comments
      if(/^\s*\|/.test(l)){ tbl.push(l); return; }
      flushT();
      if(/^\s*$/.test(l)){ if(lst){out.push('</ul>');lst=false;} return; }
      let m;
      if((m=l.match(/^!\[([^\]]*)\]\((data:[^)]+)\)\s*$/))){
        if(lst){out.push('</ul>');lst=false;}
        out.push(`<figure class="mdfig"><img src="${m[2]}" alt="${esc(m[1])}" loading="lazy"></figure>`);
        return;
      }
      if((m=l.match(/^(#{1,6})\s+(.*)/))){
        if(lst){out.push('</ul>');lst=false;}
        const n=Math.min(3,m[1].length);
        out.push(`<h${n}>${esc(m[2])}</h${n}>`); return;
      }
      if(/^\s*[-*]\s+/.test(l)){
        if(!lst){out.push('<ul>');lst=true;}
        out.push('<li>'+inline(l.replace(/^\s*[-*]\s+/,''))+'</li>'); return;
      }
      if(lst){out.push('</ul>');lst=false;}
      out.push('<p>'+inline(l)+'</p>');
    });
    flushT(); if(lst) out.push('</ul>');
    return out.join('');
  }
  function inline(s){
    return esc(s).replace(/\*\*(.+?)\*\*/g,'<b>$1</b>')
                 .replace(/\*(.+?)\*/g,'<i>$1</i>')
                 .replace(/`(.+?)`/g,'<code>$1</code>');
  }

  function currentRaw(){
    const p=P();
    if(tab==='md')   return scope==='doc'?DOCMD:p.md;
    if(tab==='txt')  return scope==='doc'?PAGES.map(x=>x.txt).join('\n\n'):p.txt;
    if(tab==='json') return scope==='doc'
        ? '['+PAGES.map(x=>x.json).join(',\n')+']' : p.json;
    if(tab==='tbl')  return (scope==='doc'?PAGES:[p]).flatMap(x=>x.tables).map(t=>t.title).join('\n');
    return '';
  }

  function render(){
    const pane=document.getElementById('pane'); const p=P();
    const src = scope==='doc' ? PAGES : [p];

    if(tab==='md'){
      const md = scope==='doc'?DOCMD:p.md;
      pane.innerHTML = md.trim()
        ? `<div class="md">${mdToHtml(md)}</div>`
        : '<div class="empty">No text extracted on this page.</div>';
    } else if(tab==='txt'){
      const t = scope==='doc'?PAGES.map(x=>x.txt).join('\n\n———\n\n'):p.txt;
      pane.innerHTML = t.trim()
        ? `<pre class="out">${esc(t)}</pre>`
        : '<div class="empty">No text extracted on this page.</div>';
    } else if(tab==='json'){
      const j = scope==='doc' ? '['+PAGES.map(x=>x.json).join(',\n')+']' : p.json;
      pane.innerHTML = `<pre class="out">${esc(j)}</pre>`;
    } else if(tab==='tbl'){
      const ts = src.flatMap(x=>x.tables);
      pane.innerHTML = ts.length
        ? ts.map(t=>`<div class="blk"><h5>${esc(t.title)}</h5>${t.html}</div>`).join('')
        : '<div class="empty">No tables on this page.</div>';
    } else if(tab==='fig'){
      const fs = src.flatMap(x=>x.figures);
      pane.innerHTML = fs.length ? fs.map(f=>{
        let g='';
        if(f.graph && f.graph.nodes && f.graph.nodes.length){
          const L=['flowchart TD'];
          f.graph.nodes.forEach(n=>L.push(`  ${n.id}["${String(n.label||'').replace(/"/g,"'")}"]`));
          (f.graph.edges||[]).forEach(e=>{
            const lb=String(e.label||'').replace(/"/g,"'");
            L.push(`  ${e.from} ${lb?`-- "${lb}" -->`:'-->'} ${e.to}`);
          });
          g=`<pre>${esc(L.join('\n'))}</pre>`;
        }
        return `<div class="figc"><div class="t">${esc(f.title)}</div>
                <div class="d">${esc(f.desc)}</div>${g}</div>`;
      }).join('') : '<div class="empty">No images or diagrams on this page.</div>';
    } else {
      const rs=p.regions;
      pane.innerHTML = rs.length ? rs.map(r=>{
        const s=styleFor(r);
        const body = r.table ? r.table
                   : (r.body ? `<pre class="out" style="max-height:200px;overflow:auto">${esc(r.body)}</pre>` : '');
        const open = sel===r.id;
        return `<div class="item ${open?'sel':''}" data-id="${r.id}">
          <div class="top">
            <span class="tag" style="color:${s.stroke};border-color:${s.stroke};background:${s.fill}">${r.kind}</span>
            <span class="cf">${r.conf}%${r.esc?' <span class="esc">◆</span>':''}</span>
          </div>
          ${open ? `<div class="meta">
              page <b>${p.n}</b> · ${r.cat} · <b>${r.status}</b><br>
              bbox <b>[${r.bbox.map(v=>v.toFixed(3)).join(', ')}]</b><br>
              agent <b>${esc(r.agent)}</b>${r.esc?' · <span class="esc">escalated to vision</span>':''}
              ${r.notes?`<br><i>${esc(r.notes)}</i>`:''}
            </div>${body}`
            : `<div class="sn">${esc(r.snip||r.notes||'—')}</div>`}
        </div>`;
      }).join('') : '<div class="empty">No regions on this page.</div>';

      pane.querySelectorAll('.item').forEach(el=>{
        el.onclick=()=>{ sel = sel===el.dataset.id ? null : el.dataset.id; render(); draw(); };
        el.onmouseenter=()=>{ hov=el.dataset.id; draw(); };
        el.onmouseleave=()=>{ hov=null; draw(); };
      });
    }
  }

  // ---------- page nav ----------
  function go(i){
    if(i<0||i>=PAGES.length) return;
    pi=i; sel=null; hov=null; rot=0;
    const first = pi===0, last = pi===PAGES.length-1;
    document.getElementById('pnum').value = P().n;
    document.getElementById('pcov').textContent = `${P().cov}% coverage · ${P().kind}`;
    document.getElementById('prev').disabled = first;
    document.getElementById('next').disabled = last;
    // The results pane has its own pager, kept in lockstep with the document --
    // reading page 3's markdown while looking at page 1 would be a trap.
    document.getElementById('rnum').textContent = P().n;
    document.getElementById('rprev').disabled = first;
    document.getElementById('rnext').disabled = last;
    legend(); render();
    img.src='data:image/jpeg;base64,'+P().img;   // onload -> fit() -> draw()
  }

  document.getElementById('prev').onclick=()=>go(pi-1);
  document.getElementById('next').onclick=()=>go(pi+1);
  document.getElementById('rprev').onclick=()=>go(pi-1);
  document.getElementById('rnext').onclick=()=>go(pi+1);
  document.getElementById('pnum').onchange=e=>{
    const n=parseInt(e.target.value,10);
    const idx=PAGES.findIndex(p=>p.n===n);
    if(idx>=0) go(idx); else e.target.value=P().n;
  };
  const zoom=f=>{
    const cx=cv.width/2, cy=cv.height/2;
    const ns=Math.max(fitS*0.4,Math.min(fitS*8,scale*f));
    ox=cx-(cx-ox)*(ns/scale); oy=cy-(cy-oy)*(ns/scale); scale=ns; draw();
  };
  document.getElementById('zi').onclick=()=>zoom(1.25);
  document.getElementById('zo').onclick=()=>zoom(1/1.25);
  document.getElementById('fit').onclick=fit;
  document.getElementById('rot').onclick=()=>{ rot=(rot+90)%360; fit(); };
  document.getElementById('tog').onclick=()=>{ show=!show; draw(); };
  document.getElementById('col').onclick=()=>{
    colourBy = colourBy==='status'?'category':'status'; legend(); render(); draw();
  };

  cv.addEventListener('mousedown',e=>{drag=true;lx=e.offsetX;ly=e.offsetY;cv.classList.add('drag');});
  window.addEventListener('mouseup',()=>{drag=false;cv.classList.remove('drag');});
  cv.addEventListener('mousemove',e=>{
    if(drag){ ox+=e.offsetX-lx; oy+=e.offsetY-ly; lx=e.offsetX; ly=e.offsetY; draw(); return; }
    const r=hit(e.offsetX,e.offsetY); const id=r?r.id:null;
    if(id!==hov){ hov=id; cv.style.cursor=id?'pointer':'grab'; draw(); }
  });
  cv.addEventListener('click',e=>{
    const r=hit(e.offsetX,e.offsetY);
    if(r){ sel=r.id; tab='reg';
      document.querySelectorAll('.tab').forEach(t=>t.classList.toggle('on',t.dataset.t==='reg'));
      render(); draw();
      const el=document.querySelector(`.item[data-id="${r.id}"]`);
      if(el) el.scrollIntoView({block:'nearest'});
    }
  });
  cv.addEventListener('wheel',e=>{
    e.preventDefault();
    const f=e.deltaY<0?1.12:1/1.12;
    const ns=Math.max(fitS*0.4,Math.min(fitS*8,scale*f));
    ox=e.offsetX-(e.offsetX-ox)*(ns/scale); oy=e.offsetY-(e.offsetY-oy)*(ns/scale);
    scale=ns; draw();
  },{passive:false});

  document.querySelectorAll('.tab').forEach(t=>{
    t.onclick=()=>{
      tab=t.dataset.t;
      document.querySelectorAll('.tab').forEach(x=>x.classList.toggle('on',x===t));
      render();
    };
  });
  document.getElementById('scope').onchange=e=>{
    scope=e.target.value;
    // In whole-document scope the results pager means nothing -- hide it rather
    // than leave a control that silently does nothing to what you are reading.
    document.querySelector('.rnav').style.display = (scope==='doc') ? 'none' : 'flex';
    render();
  };
  document.getElementById('copy').onclick=async()=>{
    const b=document.getElementById('copy');
    try{ await navigator.clipboard.writeText(currentRaw());
         b.textContent='Copied'; setTimeout(()=>b.textContent='Copy',1200); }
    catch(_){ b.textContent='Blocked'; setTimeout(()=>b.textContent='Copy',1200); }
  };

  img.onload=()=>{ resize(); fit(); };
  window.addEventListener('resize',()=>{ resize(); fit(); });
  go(0);
})();
</script>
"""
