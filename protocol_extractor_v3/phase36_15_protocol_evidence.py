"""Deterministic protocol evidence extraction for Phase 36.15 reconciliation."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass
class CriterionRow:
    criterion_type: str
    source_number: str
    source_text: str
    physical_page: int
    printed_page: str


_PRINTED_PAGE = re.compile(r"(?:^|\s)(\d{1,3})\s+/\s+(\d{1,3})(?:\s|$)")


def _printed_page_from_text(text: str) -> str:
    m = _PRINTED_PAGE.search(text or "")
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def _section_text_fitz(pdf_bytes: bytes, start_pat: re.Pattern, stop_pat: re.Pattern, cap: int = 80000) -> tuple[str, int, str]:
    import fitz
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    chunks: list[str] = []
    start_page = 0
    try:
        for i in range(doc.page_count):
            t = doc[i].get_text("text") or ""
            if start_pat.search(t):
                start_page = i + 1
                m = start_pat.search(t)
                rest = t[m.start():] if m else t
                chunks.append(rest)
                for j in range(i + 1, doc.page_count):
                    t2 = doc[j].get_text("text") or ""
                    if stop_pat.search(t2):
                        cut = stop_pat.search(t2)
                        chunks.append(t2[: cut.start()] if cut else t2)
                        body = "\n".join(chunks)[:cap]
                        return body, start_page, _printed_page_from_text(t)
                    chunks.append(t2)
                return "\n".join(chunks)[:cap], start_page, _printed_page_from_text(t)
    finally:
        doc.close()
    return "", 0, ""


def extract_introduction_subsections(pdf_bytes: bytes) -> list[dict[str, Any]]:
    """Protocol §4 Introduction subsections with page anchors."""
    import fitz
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    rows: list[dict[str, Any]] = []
    heading_re = re.compile(r"^(?P<num>4(?:\.\d+)*)\.?\s+(?P<title>.+)$")
    try:
        for i in range(doc.page_count):
            for ln in (doc[i].get_text("text") or "").splitlines():
                s = ln.strip()
                m = heading_re.match(s)
                if m and len(s) < 120:
                    rows.append({
                        "source_section": m.group("num"),
                        "source_heading": m.group("title").strip(),
                        "physical_page": i + 1,
                        "printed_page": _printed_page_from_text(doc[i].get_text("text") or ""),
                    })
    finally:
        doc.close()
    return rows


def extract_table3_objectives(pdf_bytes: bytes) -> list[dict[str, Any]]:
    """Row-level objectives/endpoints from Table 3 (fitz tables + text fallback)."""
    import fitz
    rows: list[dict[str, Any]] = []
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        for pi in range(doc.page_count):
            page = doc[pi]
            text = page.get_text("text") or ""
            if "objectives" not in text.lower() or "endpoint" not in text.lower():
                continue
            try:
                tabs = page.find_tables().tables
            except Exception:
                tabs = []
            for tb in tabs:
                data = tb.extract() or []
                if len(data) < 2:
                    continue
                hdr = " ".join(str(c or "") for c in data[0]).lower()
                if "objective" not in hdr or "endpoint" not in hdr:
                    continue
                for r in data[1:]:
                    cells = [re.sub(r"\s+", " ", str(c or "").replace("\n", " ")).strip() for c in r]
                    if not any(cells):
                        continue
                    obj = cells[0] if cells else ""
                    end = cells[1] if len(cells) > 1 else ""
                    tier = "primary" if re.search(r"(?i)^primary", obj) else (
                        "secondary" if re.search(r"(?i)secondary", obj) else "other")
                    rows.append({
                        "tier": tier,
                        "objective_text": obj,
                        "endpoint_text": end,
                        "physical_page": pi + 1,
                        "printed_page": _printed_page_from_text(text),
                        "source": "table3",
                    })
    finally:
        doc.close()
    if rows:
        return rows
    body, pg, pr = _section_text_fitz(
        pdf_bytes,
        re.compile(r"(?im)table\s+3\s*[:.]?\s*objectives\s+and\s+endpoints"),
        re.compile(r"(?im)^\s*6\.\s+"),
    )
    for ln in body.splitlines():
        if "|" in ln:
            continue
        if re.search(r"(?i)primary|secondary|exploratory", ln):
            rows.append({"tier": "text", "objective_text": ln.strip(), "endpoint_text": "",
                         "physical_page": pg, "printed_page": pr, "source": "prose"})
    return rows


def extract_eligibility_deterministic(pdf_bytes: bytes, which: str) -> list[CriterionRow]:
    """§7.1 inclusion / §7.2 exclusion — numbered items with page refs (protocol body, not ToC)."""
    import fitz

    anchor_re = (
        re.compile(r"participant\s+inclusion\s+criteria|inclusion\s+criteria", re.I) if which == "inclusion"
        else re.compile(r"participant\s+exclusion\s+criteria|exclusion\s+criteria", re.I)
    )
    stop_re = (
        re.compile(
            r"participant\s+exclusion\s+criteria|exclusion\s+criteria|^\s*7\.2(?:\s|$)",
            re.I | re.M,
        )
        if which == "inclusion"
        else re.compile(
            r"participant\s+withdrawal\s+criteria|withdrawal\s+criteria|^\s*7\.3(?:\s|$)",
            re.I | re.M,
        )
    )

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    start_i = None
    try:
        for i in range(25, doc.page_count):
            text = doc[i].get_text("text") or ""
            m = anchor_re.search(text)
            if m and (("must meet all" in text.lower() or "eligible" in text.lower()) if which == "inclusion" else ("excluded from" in text.lower() or "exclusion" in text.lower())):
                start_i = i
                break
        if start_i is None:
            for i in range(doc.page_count):
                text = doc[i].get_text("text") or ""
                m = anchor_re.search(text)
                if m:
                    start_i = i
                    break
    finally:
        pass

    buf: list[tuple[int, str]] = []
    if start_i is not None:
        try:
            for i in range(start_i, min(doc.page_count, start_i + 8)):
                text = doc[i].get_text("text") or ""
                if i == start_i:
                    m = anchor_re.search(text)
                    if m:
                        text = text[m.end():]
                sm = stop_re.search(text)
                if sm:
                    text = text[:sm.start()]
                    buf.append((i + 1, text))
                    break
                buf.append((i + 1, text))
        finally:
            doc.close()
    else:
        doc.close()

    if not buf:
        try:
            import csr_builder as _cb
            ns = type("R", (), {"pdf_bytes": pdf_bytes, "pages": []})()
            body = _cb._fitz_eligibility_window(ns, which) or ""
            if body.strip():
                buf = [(0, body)]
        except Exception:
            pass

    rows: list[CriterionRow] = []
    item_re = re.compile(r"^\s*(\d+)[\.)]\s+", re.M)
    for pg, text in buf:
        printed = _printed_page_from_text(text)
        text = re.sub(r'^Protocol, Version[^\n]+', '', text, flags=re.M)
        text = re.sub(r'^PHA022121-C306[^\n]*', '', text, flags=re.M)
        text = re.sub(r"^\s*\d{1,3}\s*$", "", text, flags=re.M)
        matches = list(item_re.finditer(text))
        for idx, m in enumerate(matches):
            num = m.group(1)
            if int(num) > 50:
                continue
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            block = text[m.end():end].strip()
            block = re.sub(r"^\s*\d{1,3}\s+/\s+\d{1,3}\s*$", "", block, flags=re.M).strip()
            if len(block) < 8 or "...." in block:
                continue
            if re.search(r"appendix|table of contents|list of tables", block[:80], re.I):
                continue
            rows.append(CriterionRow(which, num, block[:4000], pg or 0, printed))
    # de-dupe by number keeping longest text
    best: dict[str, CriterionRow] = {}
    for r in rows:
        prev = best.get(r.source_number)
        if prev is None or len(r.source_text) > len(prev.source_text):
            best[r.source_number] = r
    return [best[k] for k in sorted(best, key=lambda x: int(x))]


def extract_synopsis_statistical_methods(pdf_bytes: bytes) -> tuple[str, int, str]:
    """Synopsis 'Statistical methods' cell (deterministic scan)."""
    import fitz
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        for i in range(min(25, doc.page_count)):
            text = doc[i].get_text("text") or ""
            if "statistical methods" not in text.lower():
                continue
            for ln in text.splitlines():
                if re.match(r"(?i)statistical methods", ln.strip()):
                    idx = text.lower().find("statistical methods")
                    chunk = text[idx: idx + 2500]
                    chunk = re.sub(r"(?im)^study (?:centres|centers|sites)\b.*", "", chunk)
                    return chunk.strip(), i + 1, _printed_page_from_text(text)
            try:
                for tb in doc[i].find_tables().tables:
                    for row in tb.extract() or []:
                        cells = [str(c or "") for c in row]
                        for ci, cell in enumerate(cells):
                            if re.match(r"(?i)statistical methods", cell.strip()):
                                val = "\n".join(cells[j] for j in range(len(cells)) if j != ci).strip()
                                if val:
                                    return val[:4000], i + 1, _printed_page_from_text(text)
            except Exception:
                pass
    finally:
        doc.close()
    return "", 0, ""


def extract_csr_pdf_section(pdf_bytes: bytes, heading_match: re.Pattern, max_chars: int = 12000) -> str:
    """Text following a CSR heading in the generated PDF (rendered output check)."""
    import fitz
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        for i in range(doc.page_count):
            text = doc[i].get_text("text") or ""
            if not heading_match.search(text):
                continue
            m = heading_match.search(text)
            rest = text[m.end():]
            nxt = re.search(r"\n\s*\d+(?:\.\d+)+\s+[A-Z]", rest)
            chunk = rest[: nxt.start()] if nxt else rest
            chunk = chunk[:max_chars]
            if len(chunk) > 80:
                return chunk.strip()
        full = "\n".join(doc[i].get_text("text") or "" for i in range(doc.page_count))
        m = heading_match.search(full)
        if not m:
            return ""
        rest = full[m.end():]
        nxt = re.search(r"\n\s*\d+(?:\.\d+)+\s+[A-Z]", rest)
        return (rest[: nxt.start()] if nxt else rest)[:max_chars].strip()
    finally:
        doc.close()


def render_pdf_pages(pdf_bytes: bytes, out_dir, page_numbers: list[int], prefix: str) -> list[str]:
    import fitz
    from pathlib import Path
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    paths: list[str] = []
    try:
        for p in page_numbers:
            if 1 <= p <= doc.page_count:
                pix = doc[p - 1].get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
                fp = Path(out_dir) / f"{prefix}_p{p:03d}.png"
                pix.save(str(fp))
                paths.append(str(fp))
    finally:
        doc.close()
    return paths


def normalize_ws(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip()).lower()


def text_completeness(source: str, dest: str) -> str:
    a, b = normalize_ws(source), normalize_ws(dest)
    if not a:
        return "NO_SOURCE"
    if not b:
        return "MISSING_IN_CSR"
    if a in b or b in a:
        return "FULL"
    # token overlap
    ta = {w for w in re.findall(r"[a-z0-9]{4,}", a)}
    tb = {w for w in re.findall(r"[a-z0-9]{4,}", b)}
    if not ta:
        return "UNKNOWN"
    overlap = len(ta & tb) / max(1, len(ta))
    if overlap >= 0.85:
        return "FULL"
    if overlap >= 0.5:
        return "PARTIAL"
    return "LOW_MATCH"
