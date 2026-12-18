"""Extract named supplementary tables (Table S3, S4, ...) for CSR Section 9.5.

v2 only. The general pipeline over-segments dense clinical tables into fragments
and does not link their "Table Sn" captions, so it cannot cleanly hand back
"Table S3" as one object. This module takes the targeted route instead:

  1. Locate the "Table Sn" caption by its position on the page (skipping the
     document's own table-of-contents pages, which list every Sn).
  2. Crop from that caption down to the NEXT table caption -- across a page break
     when the table spills over -- so the crop is exactly one table.
  3. Reconstruct each crop with the vision model, which is reliable on merged
     headers and factorial-group layouts where line-based parsing is not.

The result is a clean Markdown table per requested label, ready to drop under
CSR 9.5. Bypasses v2's scanned-page-only LLM gate for this deliberate call, as
the title-page and criteria builders do.
"""
from __future__ import annotations

import asyncio
import io
import re
from dataclasses import dataclass, field

import fitz
from PIL import Image

import image_batch as _imgbatch

_CAP_RE = re.compile(r"^\s*(?:Supplementary\s+)?Table\s+S(\d+)\s*[:.]?", re.I)  # S-tables only (not Table 1)
# Protocol body tables: Table 1, Table 14.1, Table II — not supplementary Table S1..
_PROTOCOL_CAP_RE = re.compile(
    r"^\s*Table\s+(?!S\s*\d)(?P<lab>\d+(?:\.\d+)*|[IVXLC]+)\s*[:.]?",
    re.I,
)


@dataclass
class TLFTable:
    label: str            # "S3"
    title: str            # "Table S3 Demographic and Clinical Characteristics ..."
    markdown: str = ""
    footnote: str = ""    # the footnote / notes / abbreviations text printed BELOW the table
    n_images: int = 0
    error: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.markdown.strip())


@dataclass
class TLFResult:
    source: str = ""
    tables: list[TLFTable] = field(default_factory=list)


# --------------------------------------------------------------- captions
def _caption_positions(doc) -> list[tuple[int, int, float, str]]:
    """Ordered (number, page_index, y0, full_line) for real table captions.

    A table-of-contents page lists many "Table Sn" lines; a body page carries one
    at the head of its table. Pages with several matches are TOC and skipped, so
    only the genuine captions remain."""
    per_page: dict[int, list] = {}
    for pi in range(len(doc)):
        for blk in doc[pi].get_text("dict").get("blocks", []):
            for ln in blk.get("lines", []):
                text = "".join(s.get("text", "") for s in ln.get("spans", []))
                m = _CAP_RE.match(text)
                if m:
                    per_page.setdefault(pi, []).append(
                        (int(m.group(1)), pi, ln["bbox"][1], text.strip())
                    )
    out: list[tuple[int, int, float, str]] = []
    for pi, hits in per_page.items():
        if len(hits) > 4:      # a page full of "Table Sn" lines is the TOC
            continue
        out.extend(hits)
    out.sort(key=lambda h: (h[1], h[2]))
    return out


def protocol_caption_positions(doc) -> list[tuple[str, int, float, str]]:
    """Non-supplementary numbered tables (Table 1, Table II, Table 14.2, …).

    Skips TOC pages (many caption lines) and dotted-leader ToC entries; returns one
    entry per distinct label (first body occurrence)."""
    per_page: dict[int, list] = {}
    for pi in range(len(doc)):
        for blk in doc[pi].get_text("dict").get("blocks", []):
            for ln in blk.get("lines", []):
                text = "".join(s.get("text", "") for s in ln.get("spans", []))
                if "...." in text or re.search(r"\.{3,}\s*\d+\s*$", text):
                    continue
                m = _PROTOCOL_CAP_RE.match(text.strip())
                if not m:
                    continue
                lab = m.group("lab").strip()
                if not re.fullmatch(r"(?:\d+(?:\.\d+)*)|[IVXLC]+", lab, re.I):
                    continue
                per_page.setdefault(pi, []).append(
                    (lab, pi, ln["bbox"][1], text.strip())
                )
    flat: list[tuple[str, int, float, str]] = []
    for pi, hits in per_page.items():
        if len(hits) > 4:
            continue
        flat.extend(hits)
    flat.sort(key=lambda h: (h[1], h[2]))
    by_lab: dict[str, tuple[str, int, float, str]] = {}
    for lab, pi, y, line in flat:
        key = lab.upper()
        if key not in by_lab:
            by_lab[key] = (lab, pi, y, line)
    return list(by_lab.values())


def unique_supplementary_labels(positions) -> list[str]:
    """One S-label per table number (amendment/ToC repeats do not fan out vision reads)."""
    seen: set[int] = set()
    out: list[str] = []
    for num, _pi, _y, _line in positions:
        if num in seen:
            continue
        seen.add(num)
        out.append(f"S{num}")
    return out


def _crops_for(doc, num: int, positions) -> tuple[str, list[bytes]]:
    """Page-image crops covering exactly Table S<num>, and its title line."""
    idx = next((i for i, h in enumerate(positions) if h[0] == num), None)
    if idx is None:
        return "", []
    _, pi, y0, title = positions[idx]
    nxt = positions[idx + 1] if idx + 1 < len(positions) else None

    crops: list[bytes] = []
    end_page = nxt[1] if nxt else pi
    for k in range(pi, end_page + 1):
        page = doc[k]
        rect = fitz.Rect(page.rect)
        if k == pi:
            rect.y0 = max(0, y0 - 4)          # start just above the caption
        if nxt and k == nxt[1]:
            rect.y1 = nxt[2] - 2               # stop just above the next caption
        if rect.height < 8:
            continue
        pix = page.get_pixmap(dpi=170, clip=rect)
        # image_batch.prepare downscales and, for a tall crop, slices into bounded JPEG bands
        # (already encoded) — keeps each vision call within token limits.
        crops.extend(_imgbatch.prepare(pix.tobytes("png")))
    return title, crops


# ------------------------------------------------------------------- vision
_SYS = (
    "You reconstruct clinical tables from an image EXACTLY. Output GitHub-flavoured "
    "Markdown. Preserve every row, column, header and cell value verbatim, including "
    "footnote markers and units. Also capture, SEPARATELY, the footnote / notes / "
    "abbreviations text printed BELOW the table. Never omit, summarise, or invent a "
    "value. Reply with one JSON object only."
)


def _prompt(title: str, part: int, total: int) -> str:
    cont = ""
    if total > 1:
        cont = (
            f" This is image {part} of {total} of the same table (it spans a page "
            "break). Transcribe only the rows visible here; if this part has no "
            "header row, output the data rows without inventing one."
        )
    return (
        f"Reconstruct the table titled '{title}' from this image as a Markdown "
        f"table.{cont}\n\n"
        'Return: {"markdown": "the table in GitHub Markdown, verbatim", '
        '"footnote": "the footnote / notes / abbreviations text printed BELOW the table '
        "(lines beginning with *, \\u2020, \\u2021, \\u00a7, a superscript letter, "
        "'Abbreviations:', 'Note:', or definitions such as 'CI = confidence interval'), "
        'verbatim; empty string if there is none"}'
    )


def _read_crops(title: str, crops: list, *, use_repair_vision: bool = False) -> tuple:
    """Vision-read a list of page-image crops of ONE table into stitched Markdown + its footnote,
    with the same vision model the TLF path uses. Returns (markdown, footnote, error)."""
    try:
        import pip_bridge
    except Exception as e:
        return "", "", f"LLM bridge unavailable: {e}"
    gw = pip_bridge.vision_json_gateway(repair=use_repair_vision)
    orig = getattr(pip_bridge, "_ORIG_JSON", None)
    if not gw.available or orig is None:
        return "", "", "no vision model configured (set OLLAMA_API_KEY)"
    parts: list[str] = []
    foots: list[str] = []
    for i, crop in enumerate(crops, 1):
        prompt = _prompt(title, i, len(crops))

        async def _run(c=crop, p=prompt):
            return await orig(gw, system=_SYS, prompt=p, images=[c], max_tokens=4000)

        try:
            resp = asyncio.run(_run())
        except RuntimeError:
            loop = asyncio.new_event_loop()
            try:
                resp = loop.run_until_complete(_run())
            finally:
                loop.close()
        except Exception as e:
            return "", "", f"vision call failed: {type(e).__name__}: {e}"
        if resp and isinstance(resp.data, dict):
            md = resp.data.get("markdown")
            if isinstance(md, str) and md.strip():
                parts.append(md.strip())
            ft = resp.data.get("footnote")
            if isinstance(ft, str) and ft.strip():
                foots.append(ft.strip())
    # the footnote sits below the LAST part; keep the last non-empty (dedup identical repeats)
    foot = ""
    for f in foots:
        if f and f != foot:
            foot = f
    return _stitch_tables(parts), foot, ""


def _one_table(num: int, doc, positions, *, use_repair_vision: bool = False) -> TLFTable:
    label = f"S{num}"
    title, crops = _crops_for(doc, num, positions)
    if not crops:
        return TLFTable(label, title or f"Table {label}",
                        error="table not found in the document")
    md, foot, err = _read_crops(title, crops, use_repair_vision=use_repair_vision)
    if err:
        return TLFTable(label, title, n_images=len(crops), error=err)
    return TLFTable(label, title, markdown=md, footnote=foot, n_images=len(crops))


def extract_labeled_table(
    pdf_bytes: bytes, caption_regex: str, max_pages: int = 2, *, use_repair_vision: bool = False
) -> str:
    """Vision-read a table identified by a CAPTION regex (not the 'Table Sn' pattern) with the same
    gemma model — for borderless protocol tables fitz cannot detect (e.g. 'Table N: Objectives and
    Endpoints'). Finds the real caption (skips the ToC dotted-leader entry), crops from it across up
    to `max_pages`, stops at the next 'Table'/numbered-section heading, and returns stitched
    Markdown, or '' on failure."""
    import re as _re
    rx = _re.compile(caption_regex, _re.I)
    stop = _re.compile(r"(?i)^\s*(?:table\s+\d+\b|\d+(?:\.\d+)*\.?\s+[A-Z]{3,}|\d+\.\s+[A-Z][a-z])")
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return ""
    pos = None
    try:
        for pi in range(len(doc)):
            for blk in doc[pi].get_text("dict").get("blocks", []):
                for ln in blk.get("lines", []):
                    text = "".join(s.get("text", "") for s in ln.get("spans", []))
                    if rx.search(text) and "...." not in text and not _re.search(r"\.{3,}\s*\d+\s*$", text):
                        pos = (pi, ln["bbox"][1], text.strip())
                        break
                if pos:
                    break
            if pos:
                break
        if pos is None:
            doc.close()
            return ""
        pi, y0, title = pos
        end_pi = min(len(doc) - 1, pi + max_pages - 1)
        end_y = None
        # find a stop heading AFTER the caption to bound the crop
        for k in range(pi, end_pi + 1):
            for blk in doc[k].get_text("dict").get("blocks", []):
                for ln in blk.get("lines", []):
                    yy = ln["bbox"][1]
                    if k == pi and yy <= y0 + 10:
                        continue
                    text = "".join(s.get("text", "") for s in ln.get("spans", [])).strip()
                    if stop.match(text):
                        end_pi, end_y = k, yy
                        break
                if end_y is not None:
                    break
            if end_y is not None:
                break
        crops: list = []
        for k in range(pi, end_pi + 1):
            page = doc[k]
            rect = fitz.Rect(page.rect)
            if k == pi:
                rect.y0 = max(0, y0 - 4)
            if end_y is not None and k == end_pi:
                rect.y1 = max(rect.y0 + 8, end_y - 2)
            if rect.height < 8:
                continue
            pix = page.get_pixmap(dpi=170, clip=rect)
            crops.extend(_imgbatch.prepare(pix.tobytes("png")))
    finally:
        doc.close()
    if not crops:
        return ""
    md, _foot, _err = _read_crops(title, crops, use_repair_vision=use_repair_vision)
    return md or ""


def extract_region_table(
    pdf_bytes: bytes,
    page_num: int,
    bbox,
    title: str = "Table",
    *,
    y0_pad: float = 0.07,
    y1_pad: float = 0.12,
    use_repair_vision: bool = False,
) -> tuple[str, str, str]:
    """Vision-read one table region from the PDF.

    ``page_num`` is 1-based (same as ``tlf_{page}_*`` keys). ``bbox`` is normalised
    ``[x0, y0, x1, y1]`` in 0–1 page coordinates. Returns ``(markdown, footnote, error)``.
    """
    if not pdf_bytes or not bbox or len(bbox) < 4:
        return "", "", "missing pdf or bbox"
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as e:
        return "", "", f"open pdf: {e}"
    try:
        pi = max(0, min(len(doc) - 1, int(page_num) - 1))
        page = doc[pi]
        pr = page.rect
        x0, y0, x1, y1 = (float(b) for b in bbox[:4])
        rect = fitz.Rect(
            pr.x0 + x0 * pr.width,
            max(pr.y0, pr.y0 + y0 * pr.height - y0_pad * pr.height),
            pr.x0 + x1 * pr.width,
            min(pr.y1, pr.y0 + y1 * pr.height + y1_pad * pr.height),
        )
        if rect.height < 8:
            return "", "", "degenerate clip rect"
        pix = page.get_pixmap(dpi=170, clip=rect)
        crops = _imgbatch.prepare(pix.tobytes("png"))
    finally:
        doc.close()
    if not crops:
        return "", "", "no image crops"
    return _read_crops(title or "Table", crops, use_repair_vision=use_repair_vision)


def _stitch_tables(parts: list[str]) -> str:
    """Join a table split across page-crop images into one Markdown table.

    The header + separator come from the first part; a continuation part that
    repeats them (or emits its own) has those two leading rows dropped so the
    body rows append cleanly."""
    parts = [p.strip() for p in parts if p and p.strip()]
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    out = parts[0].splitlines()
    for nxt in parts[1:]:
        rows = nxt.splitlines()
        # Drop a leading header row + its |---| separator if present.
        while rows and re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", rows[0]) is None and "|" in rows[0] and len(out) > 0 and _norm(rows[0]) == _norm(out[0]):
            rows.pop(0)
        if rows and re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", rows[0]):
            rows.pop(0)
        out.extend(rows)
    return "\n".join(out).strip()


def _norm(s: str) -> str:
    return " ".join(s.split()).lower()


# ------------------------------------------------------------------ renderers
def _md_table_to_html(md: str) -> str:
    import html as _h

    rows = [r for r in md.splitlines() if r.strip()]
    body = [r for r in rows if not re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", r)]
    if not body:
        return f"<pre>{_h.escape(md)}</pre>"

    def cells(r):
        return [c.strip() for c in r.strip().strip("|").split("|")]

    head = cells(body[0])
    out = ["<table><thead><tr>"]
    out += [f"<th>{_h.escape(c)}</th>" for c in head]
    out.append("</tr></thead><tbody>")
    for r in body[1:]:
        c = cells(r)
        out.append("<tr>" + "".join(f"<td>{_h.escape(x)}</td>" for x in c) + "</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def render_markdown(res: TLFResult) -> str:
    out = ["## 9.5  EFFICACY AND SAFETY VARIABLES", ""]
    for t in res.tables:
        out += [f"### {t.title}", ""]
        out += [t.markdown if t.ok else f"_[not extracted — {t.error}]_", ""]
    return "\n".join(out)


def render_html(res: TLFResult) -> str:
    blocks = []
    for t in res.tables:
        inner = _md_table_to_html(t.markdown) if t.ok else (
            f'<div class="tlf-todo">[not extracted — {t.error}]</div>')
        blocks.append(f'<div class="tlf-t"><div class="tlf-cap">{t.title}</div>{inner}</div>')
    return f"""
<style>
  .tlf{{background:#fff;border:1px solid #e3e7ee;border-radius:12px;padding:14px 18px;
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:#101828;
    box-shadow:0 1px 3px rgba(16,24,40,.06);}}
  .tlf-h{{font-size:14px;font-weight:700;margin:2px 0 12px;letter-spacing:.02em;}}
  .tlf-t{{margin:0 0 22px;}}
  .tlf-cap{{font-size:12.5px;font-weight:700;color:#1b2333;margin:0 0 7px;}}
  .tlf-t table{{border-collapse:collapse;width:100%;font-size:11.5px;
    display:block;overflow-x:auto;white-space:nowrap;}}
  .tlf-t th{{background:#f4f6f9;border:1px solid #d0d5db;padding:6px 9px;text-align:left;
    font-weight:650;position:sticky;top:0;}}
  .tlf-t td{{border:1px solid #e3e7ee;padding:6px 9px;vertical-align:top;}}
  .tlf-t tbody tr:nth-child(even){{background:#fafbfc;}}
  .tlf-todo{{color:#c98a04;font-style:italic;}}
</style>
<div class="tlf">
  <div class="tlf-h">9.5&nbsp;&nbsp;EFFICACY AND SAFETY VARIABLES</div>
  {''.join(blocks)}
</div>"""


def render_pdf(res: TLFResult) -> bytes:
    import html as _h

    parts = ["<h2>9.5&nbsp;&nbsp;EFFICACY AND SAFETY VARIABLES</h2>"]
    for t in res.tables:
        parts.append(f"<h3>{_h.escape(t.title)}</h3>")
        parts.append(_md_table_to_html(t.markdown) if t.ok
                     else f"<p><i>[not extracted — {_h.escape(t.error)}]</i></p>")
    doc_html = f"""
    <html><head><style>
      body {{ font-family: sans-serif; font-size: 8pt; }}
      h2 {{ font-size: 11pt; }}
      h3 {{ font-size: 9.5pt; margin: 12pt 0 5pt; }}
      table {{ border-collapse: collapse; width: 100%; font-size: 7pt; }}
      th {{ background:#eef0f3; border:0.4pt solid #999; padding:2.5pt 4pt; text-align:left; }}
      td {{ border:0.4pt solid #bbb; padding:2.5pt 4pt; }}
    </style></head><body>{''.join(parts)}</body></html>"""
    story = fitz.Story(html=doc_html)
    mediabox = fitz.paper_rect("a4-l")     # landscape: these tables are wide
    frame = mediabox + (36, 36, -36, -36)
    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    more = 1
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(frame)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return buf.getvalue()


# -------------------------------------------------------------------- entry
def extract_tlf(
    pdf_bytes: bytes, labels=("S3", "S4"), source: str = "", *, use_repair_vision: bool = False
) -> TLFResult:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        positions = _caption_positions(doc)
        tables = []
        for lab in labels:
            num = int(re.sub(r"\D", "", lab))
            tables.append(_one_table(num, doc, positions, use_repair_vision=use_repair_vision))
        return TLFResult(source=source, tables=tables)
    finally:
        doc.close()
