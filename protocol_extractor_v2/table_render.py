"""Render an extracted table as a styled HTML table.

Shared by the canvas inspector and the Tables tab so a table looks the same
wherever it appears. Built from the `grid` ({headers, rows}) rather than from the
agent's raw HTML string, because the grid is the structured source of truth --
rendering from it means we escape every cell ourselves and cannot be surprised by
markup that a vision model decided to emit inside a cell.

Two presentation decisions that carry real meaning:

  * Numeric cells are right-aligned and tabular-figured. In a clinical AE table,
    a column of "142 (16.9%)" values is only scannable when the digits line up.
  * The header row is sticky, so scrolling a 27-row adverse-events table does not
    leave you guessing which column you are reading.
"""
from __future__ import annotations

import html
import re

import text_sanitize

# "142", "16.9", "-2", "1.22", "142 (16.9%)", "<0.001", "0 (0.0%)"
_NUMERIC = re.compile(r"^[<>≤≥±~=\-+]?\s*\d[\d,\.]*\s*(%|\(.*\))?$")


def is_numeric(cell: str) -> bool:
    c = (cell or "").strip()
    return bool(c) and bool(_NUMERIC.match(c))


def esc_cell(v) -> str:
    """Escape a cell for HTML, keeping only the line breaks that mean something.

    Two failure modes sit either side of this one function. HTML collapses a raw
    newline to a space, so a bulleted cell rendered as one run-on line. But
    converting *every* newline to <br> is equally wrong: a PDF wraps text to the
    column width, so "…45% in\\nsubjects with common warts." is one sentence
    split by layout, and preserving that break makes the text read as fragments.

    `unwrap_lines` rejoins the layout wraps and keeps the intentional breaks
    (list items, "Label:", end of sentence); only those survive as <br>. Applied
    here as well as at extraction, so documents extracted before this fix render
    correctly without needing a re-run.

    Escaping happens first, so the <br> we insert is the only markup that
    survives -- model-generated cell text still cannot inject HTML.
    """
    s = "" if v is None else str(v)
    if "\n" in s:
        s = text_sanitize.unwrap_lines(s)
    return html.escape(s).replace("\r\n", "\n").replace("\n", "<br>")


def table_html(
    grid: dict | None,
    *,
    caption: str = "",
    max_height: int = 420,
    dark: bool = True,
) -> str:
    """Grid -> a self-contained, scrollable HTML table."""
    if not grid or not (grid.get("rows") or grid.get("headers")):
        return '<div class="tbl-empty">No cell grid recovered for this table.</div>'

    headers = [str(h) for h in (grid.get("headers") or [])]
    rows = [[str(c) if c is not None else "" for c in r] for r in (grid.get("rows") or [])]
    ncols = len(headers) or (len(rows[0]) if rows else 0)

    # Decide alignment per column from the data, not per cell: a column is either
    # numeric or it is not, and flip-flopping alignment inside one column looks
    # like a bug.
    numeric_col = []
    for j in range(ncols):
        vals = [r[j] for r in rows if j < len(r) and r[j].strip()]
        numeric_col.append(bool(vals) and sum(is_numeric(v) for v in vals) / len(vals) >= 0.6)

    bg    = "#0f1419" if dark else "#ffffff"
    panel = "#161b22" if dark else "#f6f8fa"
    line  = "#2a3140" if dark else "#d8dee4"
    txt   = "#e6edf3" if dark else "#1f2328"
    muted = "#8b96a5" if dark else "#59636e"
    zebra = "#12171f" if dark else "#fbfcfd"

    thead = ""
    if headers:
        ths = "".join(
            f'<th style="text-align:{"left" if j == 0 else "center"}">'
            f"{esc_cell(h)}</th>"
            for j, h in enumerate(headers)
        )
        thead = f"<thead><tr>{ths}</tr></thead>"

    trs = []
    for r in rows:
        cells = []
        for j in range(ncols):
            v = r[j] if j < len(r) else ""
            align = "left" if j == 0 else "center"
            cls = ' class="num"' if numeric_col[j] else ""
            cells.append(f'<td style="text-align:{align}"{cls}>{esc_cell(v)}</td>')
        trs.append(f"<tr>{''.join(cells)}</tr>")
    tbody = f"<tbody>{''.join(trs)}</tbody>"

    cap = f'<div class="tbl-cap">{html.escape(caption)}</div>' if caption else ""

    return f"""
<style>
  .tbl-wrap {{
    border:1px solid {line}; border-radius:8px; overflow:hidden; background:{bg};
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
  }}
  .tbl-cap {{
    padding:8px 12px; font-size:11.5px; color:{muted}; background:{panel};
    border-bottom:1px solid {line};
  }}
  .tbl-scroll {{ max-height:{max_height}px; overflow:auto; }}
  .tbl-scroll table {{ border-collapse:collapse; width:100%; font-size:12.5px; color:{txt}; }}
  .tbl-scroll th {{
    position:sticky; top:0; z-index:1;
    background:{panel}; color:{txt}; font-weight:600; font-size:11.5px;
    padding:9px 12px; border-bottom:2px solid {line}; white-space:nowrap;
  }}
  .tbl-scroll td {{
    padding:7px 12px; border-bottom:1px solid {line}; vertical-align:top;
    line-height:1.45;
  }}
  .tbl-scroll td.num {{ font-variant-numeric:tabular-nums;
                        font-family:ui-monospace,SFMono-Regular,Menlo,monospace;
                        white-space:nowrap; }}
  .tbl-scroll tbody tr:nth-child(even) {{ background:{zebra}; }}
  .tbl-scroll tbody tr:hover {{ background:{panel}; }}
  .tbl-scroll tbody tr:last-child td {{ border-bottom:0; }}
  .tbl-empty {{ color:{muted}; font-size:12px; padding:14px; border:1px dashed {line};
                border-radius:8px; text-align:center; }}
</style>
<div class="tbl-wrap">
  {cap}
  <div class="tbl-scroll"><table>{thead}{tbody}</table></div>
</div>"""


def table_json(grid: dict | None, *, page: int, region_id: str, agent: str,
               confidence: float, bbox: list[float], escalated: bool,
               continues: bool = False) -> str:
    """Table as JSON, carrying the provenance that makes it auditable.

    A bare {headers, rows} dump is not enough for a regulated document: the
    consumer has to be able to get back to the pixels this came from and know
    which agent produced it.
    """
    import json

    headers = [str(h) for h in (grid or {}).get("headers", [])]
    rows = [[str(c) if c is not None else "" for c in r] for r in (grid or {}).get("rows", [])]
    return json.dumps(
        {
            "table": {
                "n_rows": len(rows),
                "n_cols": len(headers) or (len(rows[0]) if rows else 0),
                "headers": headers,
                "rows": rows,
                "records": [dict(zip(headers, r)) for r in rows] if headers else [],
                "is_continuation": continues,
            },
            "provenance": {
                "page": page,
                "region_id": region_id,
                "bbox": [round(v, 4) for v in bbox],
                "extracting_agent": agent,
                "confidence": round(confidence, 1),
                "escalated_to_vision": escalated,
            },
        },
        indent=2,
        ensure_ascii=False,
    )


def table_pdf(grid: dict | None, *, title: str = "", subtitle: str = "") -> bytes:
    """Render one table to its own PDF.

    Uses PyMuPDF's Story engine, which lays out HTML into PDF pages and handles
    the pagination for us -- a 26-row adverse-events table has to be able to
    flow onto a second page rather than being clipped.

    Landscape A4: extracted clinical tables are wide far more often than they
    are tall, and a clipped column is worse than a rotated page.
    """
    import fitz

    headers = [str(h) for h in (grid or {}).get("headers", [])]
    rows = [[str(c) if c is not None else "" for c in r] for r in (grid or {}).get("rows", [])]
    if not headers and not rows:
        raise ValueError("no table grid to render")

    ncols = len(headers) or (len(rows[0]) if rows else 0)
    numeric_col = []
    for j in range(ncols):
        vals = [r[j] for r in rows if j < len(r) and r[j].strip()]
        numeric_col.append(bool(vals) and sum(is_numeric(v) for v in vals) / len(vals) >= 0.6)

    def cells(tag: str, vals: list[str]) -> str:
        return "".join(
            f'<{tag} align="{"right" if numeric_col[j] else "left"}">'
            f"{html.escape(vals[j] if j < len(vals) else '')}</{tag}>"
            for j in range(ncols)
        )

    thead = f"<tr>{cells('th', headers)}</tr>" if headers else ""
    tbody = "".join(f"<tr>{cells('td', r)}</tr>" for r in rows)

    doc_html = f"""
    <html><head><style>
      body {{ font-family: sans-serif; }}
      h1 {{ font-size: 13pt; margin: 0 0 2pt 0; }}
      p.sub {{ font-size: 8pt; color: #666; margin: 0 0 8pt 0; }}
      table {{ border-collapse: collapse; width: 100%; font-size: 8pt; }}
      th {{ background: #eef0f3; border: 0.5pt solid #999; padding: 4pt 6pt;
            text-align: left; font-weight: bold; }}
      td {{ border: 0.5pt solid #bbb; padding: 4pt 6pt; }}
    </style></head><body>
      {f'<h1>{html.escape(title)}</h1>' if title else ''}
      {f'<p class="sub">{html.escape(subtitle)}</p>' if subtitle else ''}
      <table>{f'<thead>{thead}</thead>' if thead else ''}<tbody>{tbody}</tbody></table>
    </body></html>"""

    import io as _io

    story = fitz.Story(html=doc_html)
    mediabox = fitz.paper_rect("a4-l")        # landscape
    frame = mediabox + (36, 36, -36, -36)     # 0.5" margins

    buf = _io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    more = 1
    while more:                                # Story paginates the table for us
        device = writer.begin_page(mediabox)
        more, _ = story.place(frame)
        story.draw(device)
        writer.end_page()
    writer.close()
    return buf.getvalue()


def table_fragment(grid: dict | None, *, max_height: int = 240) -> str:
    """Compact variant for the canvas inspector, which is already inside styled HTML."""
    if not grid or not grid.get("rows"):
        return ""
    headers = [str(h) for h in (grid.get("headers") or [])]
    rows = [[str(c) if c is not None else "" for c in r] for r in grid["rows"]]
    ncols = len(headers) or (len(rows[0]) if rows else 0)

    numeric_col = []
    for j in range(ncols):
        vals = [r[j] for r in rows if j < len(r) and r[j].strip()]
        numeric_col.append(bool(vals) and sum(is_numeric(v) for v in vals) / len(vals) >= 0.6)

    th = "".join(
        f'<th style="text-align:{"right" if numeric_col[j] else "left"}">{esc_cell(h)}</th>'
        for j, h in enumerate(headers)
    )
    body = "".join(
        "<tr>"
        + "".join(
            f'<td style="text-align:{"right" if numeric_col[j] else "left"}"'
            f'{" class=num" if numeric_col[j] else ""}>'
            f'{esc_cell(r[j] if j < len(r) else "")}</td>'
            for j in range(ncols)
        )
        + "</tr>"
        for r in rows
    )
    return (
        f'<div class="ins-tbl" style="max-height:{max_height}px">'
        f"<table>{f'<thead><tr>{th}</tr></thead>' if th else ''}<tbody>{body}</tbody></table></div>"
    )
