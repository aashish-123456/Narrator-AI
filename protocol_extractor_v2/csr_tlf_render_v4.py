"""CSR v4.1 inline table/figure HTML blocks (name → summary → body → caption).

Used by csr_export for every TLF insert (home subsections and §14 display set).
"""
from __future__ import annotations

import hashlib
import re
from typing import Callable

from csr_exc import swallow
from csr_flush_typography import (
    P_FIG_CAP,
    P_FIG_DESC,
    P_FIG_FN,
    P_FIG_TITLE,
    P_HOME_TAG,
    P_MEDIA,
    P_TABLE_FN,
    P_TABLE_FN_LABEL,
    P_TABLE_SUMMARY,
    P_TABLE_TITLE,
    wrap_flush_stack,
)


def table_display_name(item) -> str:
    import csr_assembly as _asm

    md = getattr(item, "markdown", "") or ""
    formal = (getattr(item, "formal_caption", None) or "").strip()
    if formal and _asm.is_valid_table_caption(formal, md):
        return formal
    name = (getattr(item, "name", None) or "").strip()
    if name and _asm.is_valid_table_caption(name, md):
        return name
    return "Table"


# USER (Dec-22): set per export by csr_export -- callable(item, footnote) -> footnote that checks the
# footnote really sits on the table's OWN source page(s) and corrects / clears a mis-bound one.
FOOTNOTE_VERIFIER = None


def table_footnote_text(item) -> str:
    foot = (getattr(item, "footnote", None) or "").strip()
    if not foot:
        return ""
    if FOOTNOTE_VERIFIER is not None:
        try:
            foot = (FOOTNOTE_VERIFIER(item, foot) or "").strip()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_tlf_render_v4 footnote verify")
        if not foot:
            return ""
    try:
        import csr_protocol_ref_scrub as _prs

        foot = _prs.scrub_protocol_section_refs(foot)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tlf_render_v4")
    return foot


def table_caption_text(item) -> str:
    """Italic line below the grid — footnotes only (not a duplicate of the bold title)."""
    return table_footnote_text(item)


def home_subsection_label(item) -> str:
    sec = (getattr(item, "section", None) or "").strip()
    sec_name = (getattr(item, "section_name", None) or "").strip()
    if sec and sec_name:
        return f"§{sec} {sec_name}"
    if sec:
        return f"§{sec}"
    return ""


def _trim_summary_redundancy(name: str, summ: str) -> str:
    """Normalize summary voice for render (caption sits above; opener uses 'The table below …')."""
    if not summ:
        return ""
    try:
        import csr_assembly as _asm

        return _asm.normalize_table_summary_opener(name, summ)
    except Exception:
        return (summ or "").strip()


def _tag_home_in_csr_body() -> bool:
    import os

    return os.environ.get("CSR_TAG_HOME_SUBSECTION", "0").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _fallback_caption_from_grid(md: str) -> str:
    """Derive a sensible caption for a table that has no name/caption, from its header row,
    so no table renders with a blank title (csr-verify: uncaptioned §12.2.2 grade table).
    Recognises the common CTCAE/severity 'Grade | Description' reference table; otherwise
    builds a neutral caption from the first two column headers."""
    first = ""
    for line in (md or "").splitlines():
        if line.strip():
            first = line
            break
    cells = [c.strip().lower() for c in first.split("|") if c.strip()]
    if not cells:
        return "Table"
    if "grade" in cells and ("description" in cells or "severity" in " ".join(cells)):
        return "Adverse Event Severity Grading"
    heads = [c.title() for c in cells[:2] if c and not c.isdigit()]
    return "Table: " + " by ".join(heads) if heads else "Table"


def render_table_block_v4(
    item,
    *,
    grid_html: Callable[[str], str],
    esc: Callable[[str], str],
    tag_home: bool = False,
) -> str:
    """One table: bold caption → summary → verbatim grid → footnotes (normal body, per protocol)."""
    name = table_display_name(item)
    if not (name or "").strip():
        name = _fallback_caption_from_grid(getattr(item, "markdown", "") or "")
    foot = table_footnote_text(item)
    md = getattr(item, "markdown", "") or ""
    summ = _trim_summary_redundancy(name, (getattr(item, "summary", None) or "").strip())
    if summ:
        try:
            import csr_protocol_ref_scrub as _prs

            summ = _prs.scrub_protocol_section_refs(summ)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_tlf_render_v4")
    try:
        import csr_table_intelligence as _tic
        import csr_assembly as _asm

        if summ == _tic.SUMMARY_INCOMPLETE:
            summ = ""
        elif summ and _tic.summary_is_degenerate_grid_narrative(summ):
            summ = ""
        elif summ and _asm._grid_is_degenerate(md):
            summ = ""
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tlf_render_v4")
    parts: list[str] = []
    if tag_home and not _tag_home_in_csr_body():
        tag_home = False
    if tag_home:
        home = home_subsection_label(item)
        if home:
            parts.append(
                f"<p style='{P_HOME_TAG}'>Home subsection: {esc(home)}</p>"
            )
    parts.append(f"<p style='{P_TABLE_TITLE}'>{esc(name)}</p>")
    try:
        import csr_assembly as _asm
        _degenerate = _asm._grid_is_degenerate(md)
    except Exception:
        _degenerate = False
    if _degenerate:
        # The grid could not be parsed into a usable table. Emitting the stub + its orphaned
        # footnotes only adds noise to the delivered CSR (the data is lost either way, and the
        # footnotes stranded here read as another table's footnotes under the wrong heading).
        # So by default render NOTHING for a degenerate table; set CSR_SHOW_BROKEN_TABLES=1 to
        # restore the "could not be extracted" stub for debugging / source triage.
        import os as _os
        if _os.environ.get("CSR_SHOW_BROKEN_TABLES", "0").strip().lower() not in (
                "1", "true", "yes", "on"):
            return ""
        parts.append(
            f"<p style='{P_TABLE_SUMMARY}'><i>[Table could not be extracted into a readable grid "
            f"from the source — review the source document and re-extract.]</i></p>")
        if foot:
            parts.append(f"<p style='{P_TABLE_FN_LABEL}'><b>Table footnotes:</b></p>")
            for para in re.split(r"\n\s*\n", foot):
                para = para.strip()
                if para:
                    parts.append(f"<p style='{P_TABLE_FN}'>{esc(para)}</p>")
        return wrap_flush_stack("".join(parts))
    if summ:
        parts.append(f"<p style='{P_TABLE_SUMMARY}'>{esc(summ)}</p>")
    parts.append(grid_html(md))
    if foot:
        parts.append(f"<p style='{P_TABLE_FN_LABEL}'><b>Table footnotes:</b></p>")
        for para in re.split(r"\n\s*\n", foot):
            para = para.strip()
            if not para:
                continue
            parts.append(f"<p style='{P_TABLE_FN}'>{esc(para)}</p>")
    return wrap_flush_stack("".join(parts))


def placement_id(item) -> str:
    """Stable identity for one table instance (same grid must not render twice in one block)."""
    for name in ("evidence_id", "key", "table_id"):
        value = getattr(item, name, None)
        if value not in (None, ""):
            return str(value)
    dn = table_display_name(item).lower().strip()
    md = (getattr(item, "markdown", "") or "").strip()
    if dn and dn != "table" and md:
        digest = hashlib.sha256((dn + "\n" + md[:800]).encode("utf-8", "ignore")).hexdigest()[:20]
        return f"grid:{digest}"
    if dn and dn != "table":
        return f"name:{dn}"
    return "object:" + str(id(item))


def unique_for_location(items) -> tuple[list, list]:
    """Keep the first item for each stable id inside one intended location."""
    seen: set[str] = set()
    kept, dropped = [], []
    for item in items or []:
        ident = placement_id(item)
        if ident in seen:
            dropped.append({
                "placement_id": ident,
                "name": table_display_name(item),
                "reason": "same table instance already placed in this location",
            })
            continue
        seen.add(ident)
        kept.append(item)
    return kept, dropped


def render_tables_html_v4(
    items,
    *,
    grid_html: Callable[[str], str],
    esc: Callable[[str], str],
    wrap: Callable[[str], str],
    tag_home: bool = False,
    empty_message: str = "<p><i>No tables.</i></p>",
) -> str:
    kept, _dropped = unique_for_location(items)
    parts = [
        render_table_block_v4(it, grid_html=grid_html, esc=esc, tag_home=tag_home)
        for it in kept
    ]
    return wrap("".join(parts) if parts else empty_message)


def coverage_map_html(items, *, esc: Callable[[str], str], wrap: Callable[[str], str]) -> str:
    """§14 tail: table families / home subsections (v4.1 display-set coverage map)."""
    from csr_flush_typography import P_HEAD_SEC, stack_p

    by_sec: dict[str, list[str]] = {}
    kept, _dropped = unique_for_location(items)
    for it in kept:
        home = home_subsection_label(it) or "§14 (unrouted)"
        by_sec.setdefault(home, []).append(table_display_name(it))
    if not by_sec:
        return ""
    cell = stack_p("padding:4pt 0;border:0.5pt solid #999;")
    rows = []
    for home in sorted(by_sec.keys(), key=lambda s: re.sub(r"\D", "", s) or s):
        titles = "; ".join(by_sec[home][:8])
        if len(by_sec[home]) > 8:
            titles += f" (+{len(by_sec[home]) - 8} more)"
        rows.append(f"<tr><td style='{cell}'>{esc(home)}</td>"
                    f"<td style='{cell}'>{esc(titles)}</td></tr>")
    th = stack_p("padding:4pt 0;border:0.5pt solid #999;background:#eef0f6;font-weight:bold;")
    table = (
        f"<p style='{P_HEAD_SEC}'>TLF coverage map (home subsections)</p>"
        f"<table style='border-collapse:collapse;width:100%;font-size:9pt;margin-left:0;'>"
        f"<tr><th style='{th}'>Home subsection</th><th style='{th}'>Tables</th></tr>"
        + "".join(rows)
        + "</table>"
    )
    return wrap(wrap_flush_stack(table))


def render_figure_block_v4(
    figure,
    index: int,
    *,
    esc: Callable[[str], str],
    img_html: str,
) -> str:
    """v4.1 figure: bold name → description → image → italic caption (+ footnotes when present)."""
    try:
        import csr_figures as _cf

        name = _cf.figure_csr_label(figure)
    except Exception:
        num = (getattr(figure, "number", "") or "").strip()
        title = (getattr(figure, "title", "") or "").strip()
        name = f"Figure {num}" if num else f"Figure {index + 1}"
        if title:
            name = f"{name}: {title}"
    p1 = (getattr(figure, "para1", "") or "").strip()
    p2 = (getattr(figure, "para2", "") or "").strip()
    if not p1 and not p2:
        expl = getattr(figure, "explanation", "") or ""
        if isinstance(expl, dict):
            p1, p2 = expl.get("paragraph_1", ""), expl.get("paragraph_2", "")
        else:
            p1 = str(expl or "").strip()
    desc = " ".join(x for x in (p1, p2) if x).strip()
    title = (getattr(figure, "title", "") or "").strip()
    cap = figure.caption if hasattr(figure, "caption") else (title or name)
    parts = [f"<p style='{P_FIG_TITLE}'>{esc(name)}</p>"]
    orig = (getattr(figure, "orig_number", "") or "").strip()
    src = (getattr(figure, "source_document", "") or "").strip()
    # "(Source: Protocol Figure S1)" provenance line is OFF by default (user, Dec-22: no source lines
    # anywhere in the CSR). Re-enable with CSR_FIGURE_SOURCE=1.
    import os as _os
    _show_src = _os.environ.get("CSR_FIGURE_SOURCE", "0").strip().lower() in ("1", "true", "yes", "on")
    if _show_src and orig and orig != (getattr(figure, "number", "") or "").strip():
        parts.append(
            f"<p style='margin:0 0 6pt;font-size:8.5pt;color:#555;'>"
            f"{esc(f'(Source: {src} Figure {orig})' if src else f'(Source figure {orig})')}</p>"
        )
    if desc:
        parts.append(f"<p style='{P_FIG_DESC}'>{esc(desc)}</p>")
    if img_html:
        parts.append(img_html)
    parts.append(f"<p style='{P_FIG_CAP}'><i>{esc(cap)}</i></p>")
    fn = (getattr(figure, "footnote", None) or "").strip()
    if fn:
        parts.append(f"<p style='{P_TABLE_FN_LABEL}'><b>Figure footnotes:</b></p>")
        for para in re.split(r"\n\s*\n", fn):
            para = para.strip()
            if para:
                parts.append(f"<p style='{P_FIG_FN}'>{esc(para)}</p>")
    return wrap_flush_stack("".join(parts))