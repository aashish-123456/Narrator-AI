"""Text-layer table refinement via LangExtract (v2 only).

Born-digital PDFs carry a perfect text layer. Vision reconstructs table STRUCTURE
well but misreads dense glyphs -- a dropped minus sign inside a range, a middot as a
period, a letter swapped in a label (measured on Tables S3 / S27). LangExtract reads
the text layer and lets the model organise the correct characters into rows, so those
perception errors cannot happen.

Used ONLY for dense-numeric tables on digital pages, and only its DATA ROWS are taken
(the vision headers are kept). Anything short of a full read -- no text layer, an
error, or fewer rows than vision already found -- returns None and the caller keeps
the vision grid, so this is never worse than before. Disable with LX_TABLE_REFINE=0.

Backend: the same gemma the pipeline already uses, via Ollama Cloud's OpenAI-compatible
endpoint. No new model or key.
"""
from __future__ import annotations

import os
import re

_ENABLED = os.environ.get("LX_TABLE_REFINE", "1") != "0"
_MIN_ROWS = 3

# Per-process cache of refined results, keyed on the exact table text + columns. The
# CSR "Build" is clicked repeatedly; without this every rebuild re-ran a slow LLM call
# per dense table. Same table (same text) -> instant cache hit on the next build.
_CACHE: dict = {}


def available() -> bool:
    if not _ENABLED:
        return False
    try:
        import langextract  # noqa: F401
        from langextract.providers.openai import OpenAILanguageModel  # noqa: F401
        from pip_api.config import get_settings
        s = get_settings()
        return bool(s.ollama_api_key) and "ollama" in (s.ollama_base_url or "")
    except Exception:
        return False


def _model():
    import langextract as lx
    from langextract.providers.openai import OpenAILanguageModel
    from pip_api.config import get_settings
    s = get_settings()
    base = (s.ollama_base_url or "").rstrip("/")
    if not base.endswith("/v1"):
        base += "/v1"
    return OpenAILanguageModel(
        model_id=s.ollama_model, api_key=s.ollama_api_key, base_url=base,
        format_type=lx.data.FormatType.JSON, temperature=0)


def _region_text(result, page_num: int, bbox) -> str:
    """The text-layer content of the table's region, in reading order."""
    try:
        import fitz
        doc = fitz.open(stream=result.pdf_bytes, filetype="pdf")
        pg = doc[page_num - 1]
        r = pg.rect
        pad = 0.012
        # Clip VERTICALLY only (full page width): a table label sits at the very left
        # margin, and clipping to bbox[0] would shave the first letter off it
        # ("Median" -> "edian"). Other tables on the page fall in different y-bands.
        clip = fitz.Rect(0.0, max(0.0, bbox[1] - pad) * r.height,
                         r.width, min(1.0, bbox[3] + pad) * r.height)
        txt = pg.get_text("text", clip=clip)
        doc.close()
        return "\n".join(ln.strip() for ln in txt.splitlines() if ln.strip())
    except Exception:
        return ""


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s).lower()).strip()


def _fix_label(lab: str, lines: list, lines_norm: list) -> str:
    """Repair a rare LLM label slip against the source lines: if the label is contained
    in exactly ONE source line and is only slightly shorter (a truncation like
    'edian…' for 'Median…'), use the source line. Multi-line-wrapped labels the LLM
    correctly joined match no single line and are left as-is."""
    ln = _norm(lab)
    if not ln:
        return lab
    if ln in lines_norm:                                  # already an exact source line
        return lab
    cont = [orig for orig, n in zip(lines, lines_norm)
            if ln in n and 0 < len(n) - len(ln) <= 3]
    return cont[0] if len(cont) == 1 else lab


def _extract_rows(text: str, value_cols: list):
    """Run LangExtract over `text` and return rows [[label, v1..vn], ...] mapped to the
    given value columns, or None on error. Shared by refine_rows / refine_continuation."""
    ncol = len(value_cols)
    try:
        import langextract as lx
        keys = [f"col{i + 1}" for i in range(ncol)]
        v1 = [f"v{i + 1}" for i in range(ncol)]
        v2 = [f"w{i + 1}" for i in range(ncol)]
        ex_text = "Example label A\n" + "\n".join(v1) + "\nExample label B\n" + "\n".join(v2)
        example = lx.data.ExampleData(text=ex_text, extractions=[
            lx.data.Extraction(extraction_class="row", extraction_text="Example label A",
                               attributes=dict(zip(keys, v1))),
            lx.data.Extraction(extraction_class="row", extraction_text="Example label B",
                               attributes=dict(zip(keys, v2))),
        ])
        colmap = "; ".join(f"{k} = {h}" for k, h in zip(keys, value_cols) if str(h).strip())
        prompt = (
            "Extract every data row of this table from the text. For each row, "
            "extraction_text is the row's leftmost label copied EXACTLY as written -- keep "
            "every minus sign, middot, symbol and letter. attributes give the "
            f"{ncol} value columns left-to-right, each copied exactly. "
            + (f"The columns are: {colmap}. " if colmap else "")
            + "A section-header row that has a label but no values gets empty attributes. "
            "Do not invent, reorder, merge or skip rows."
        )
        res = lx.extract(
            text_or_documents=text, prompt_description=prompt, examples=[example],
            model=_model(), max_char_buffer=12000, fence_output=True,
            use_schema_constraints=False, show_progress=False)
    except Exception:
        return None

    exs = list(getattr(res, "extractions", None) or [])

    def _pos(e):
        ci = getattr(e, "char_interval", None)
        return getattr(ci, "start_pos", 0) if ci is not None else 0

    exs.sort(key=_pos)
    src_lines = [ln for ln in text.split("\n") if ln.strip()]
    src_norm = [_norm(ln) for ln in src_lines]
    rows = []
    for e in exs:
        lab = (getattr(e, "extraction_text", "") or "").strip()
        if not lab:
            continue
        lab = _fix_label(lab, src_lines, src_norm)
        attrs = getattr(e, "attributes", None) or {}
        row = [lab] + [str(attrs.get(k, "") or "").strip() for k in keys]
        if rows and row == rows[-1]:          # LangExtract occasionally repeats an edge row
            continue
        rows.append(row)
    return rows


def refine_rows(result, page_num: int, bbox, headers: list, vision_rows: list):
    """Data rows read from the text layer, mapped to `headers`' columns -- or None to
    keep the vision grid (no text layer, an error, or an incomplete read)."""
    if not available():
        return None
    value_cols = list(headers[1:])
    if len(value_cols) < 1:
        return None
    text = _region_text(result, page_num, bbox)
    if len(text) < 40:
        return None
    vis_data = sum(1 for r in vision_rows if any((c or "").strip() for c in r))
    key = ("rows", hash(text), tuple(value_cols), vis_data)
    if key in _CACHE:
        return _CACHE[key]

    rows = _extract_rows(text, value_cols)
    # Accept only a COMPLETE, non-runaway read; otherwise keep vision. This guards
    # against a partial extraction (too few rows) or a mis-laid-out / hallucinated one
    # (far too many) quietly replacing a good vision grid.
    if rows is not None:
        # Drop a row that merely echoes the column-0 header -- LangExtract sometimes
        # re-reads the header line as a value-less data row (e.g. S27's 'Adverse event').
        h0 = _norm(str(headers[0])) if headers and str(headers[0]).strip() else ""
        if h0:
            rows = [r for r in rows if _norm(str(r[0])) != h0]
        lo = max(_MIN_ROWS, int(0.7 * vis_data))
        hi = int(1.5 * vis_data) + 3
        if not (lo <= len(rows) <= hi):
            rows = None
    _CACHE[key] = rows
    return rows


def refine_continuation(result, page_num: int, top_y: float, headers: list,
                        cont_headers: list, vision_rows: list):
    """The data rows of a table's continuation on `page_num`, read from the text layer
    between top_y and the page foot -- capturing rows the vision region MISSED (its box
    is often truncated, e.g. S3's page-12 part stopped at 'Weaned', dropping Prophylaxis
    and Baseline ART regimen). Returns None to keep the vision continuation.

    Unlike refine_rows there is no upper bound: a continuation is EXPECTED to yield more
    rows than the truncated vision region found. A repeated header row is dropped.
    """
    if not available():
        return None
    value_cols = list(headers[1:])
    if len(value_cols) < 1:
        return None
    # Full page width, from just above the continuation down to the page foot.
    text = _region_text(result, page_num, [0.0, max(0.0, top_y - 0.01), 1.0, 0.95])
    if len(text) < 40:
        return None
    vis = sum(1 for r in vision_rows if any((c or "").strip() for c in r))
    key = ("cont", hash(text), tuple(value_cols), tuple(cont_headers or ()), vis)
    if key in _CACHE:
        return _CACHE[key]

    rows = _extract_rows(text, value_cols) or []
    drop = {_norm(h) for h in (cont_headers or []) if str(h).strip()}
    rows = [r for r in rows if _norm(r[0]) not in drop]     # strip repeated header
    if len(rows) < max(_MIN_ROWS, vis):     # must be at least as complete as vision
        rows = None
    _CACHE[key] = rows
    return rows
