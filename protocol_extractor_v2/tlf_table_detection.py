"""Multi-signal table detection (candidates, not clinical conclusions)."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from tlf_intelligence_schemas import DetectionSignals

_CAPTION_RE = re.compile(
    r"(?im)^\s*(?:supplementary\s+|appendix\s+)?(?:table|listing|figure)\s+"
    r"(?:s?\d+[\w.-]*|\d+(?:\.\d+)*)[\s:.\-–—]*(.*)$",
)
_TABLE_REF_RE = re.compile(
    r"(?i)\b(?:see|as shown in|summarized in|presented in)\s+"
    r"(?:supplementary\s+)?table\s+(?:s?\d+|\d+(?:\.\d+)*)",
)
_CLINICAL_RE = [
    (re.compile(r"\bn\s*\(\s*%\s*\)|\bn/N\b", re.I), "n_percent"),
    (re.compile(r"\b95\s*%\s*ci\b|\bconfidence interval", re.I), "ci"),
    (re.compile(r"\bp\s*[<=>]\s*0?\.\d+", re.I), "p_value"),
    (re.compile(r"\bmean\s*\(?\s*sd\s*\)?|\bmedian\s*\(?\s*iqr", re.I), "summary_stats"),
    (re.compile(r"\btreatment (group|arm)\b|\bplacebo\b", re.I), "treatment"),
    (re.compile(r"\badverse event|\bsae\b|\bserious adverse", re.I), "safety"),
    (re.compile(r"\befficacy|\bprimary endpoint|\bsecondary endpoint", re.I), "efficacy"),
    (re.compile(r"\bbaseline|\bdemographic", re.I), "baseline"),
    (re.compile(r"\bitt\b|\bmitt\b|\bsafety population|\bfas\b", re.I), "population"),
]


@dataclass
class TableCandidate:
    page: int  # 1-based physical
    table_index: int
    bbox: tuple[float, float, float, float] | None
    rows: list[list[str]]
    signals: DetectionSignals = field(default_factory=DetectionSignals)
    caption: str = ""
    table_number: str = ""
    section_heading: str = ""
    page_text: str = ""
    scanned_page: bool = False
    ocr_confidence: float | None = None

    @property
    def table_id_seed(self) -> str:
        return f"{self.page}:{self.table_index}"


def _populated_rows(rows: list[list[str]]) -> list[list[str]]:
    out = []
    for r in rows or []:
        if r and sum(1 for c in r if (c or "").strip()) >= 2:
            out.append(r)
    return out


def _empty_cell_ratio(rows: list[list[str]]) -> float:
    cells = [c for r in rows for c in r]
    if not cells:
        return 1.0
    empty = sum(1 for c in cells if not (c or "").strip())
    return empty / len(cells)


def _text_layout_score(text: str) -> tuple[bool, dict]:
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    if len(lines) < 3:
        return False, {}
    col_gaps = []
    for ln in lines[:40]:
        parts = re.split(r"\s{2,}|\t", ln.strip())
        if len(parts) >= 3:
            col_gaps.append(len(parts))
    if not col_gaps:
        return False, {}
    avg = sum(col_gaps) / len(col_gaps)
    stable = sum(1 for g in col_gaps if abs(g - avg) <= 1) / len(col_gaps)
    ok = len(col_gaps) >= 3 and stable >= 0.6 and avg >= 3
    return ok, {"layout_rows": len(col_gaps), "avg_columns": round(avg, 2), "stability": round(stable, 3)}


def _page_is_scanned(pg) -> bool:
    try:
        text = (pg.get_text("text") or "").strip()
        imgs = pg.get_images(full=True)
        if len(text) < 40 and len(imgs) >= 1:
            return True
        blocks = pg.get_text("dict").get("blocks") or []
        text_area = sum(
            (b.get("bbox", [0, 0, 0, 0])[2] - b.get("bbox", [0, 0, 0, 0])[0])
            * (b.get("bbox", [0, 0, 0, 0])[3] - b.get("bbox", [0, 0, 0, 0])[1])
            for b in blocks if b.get("type") == 0
        )
        page_area = abs(pg.rect.width * pg.rect.height) or 1
        return text_area / page_area < 0.02 and len(imgs) >= 1
    except Exception:
        return False


def _try_local_ocr(pg) -> tuple[str, float | None]:
    """Optional Tesseract OCR — never calls vision LLM."""
    try:
        import pytesseract
        from PIL import Image
        import fitz

        pix = pg.get_pixmap(dpi=150)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
        confs = [int(c) for c in data.get("conf", []) if str(c).lstrip("-").isdigit() and int(c) >= 0]
        text = pytesseract.image_to_string(img)
        conf = (sum(confs) / len(confs) / 100.0) if confs else None
        return text, conf
    except Exception:
        return "", None


def _find_caption(page_text: str, table_number_hint: str = "") -> tuple[str, str]:
    caps = []
    for m in _CAPTION_RE.finditer(page_text or ""):
        num = re.sub(r"\s+", " ", m.group(0).splitlines()[0][:80]).strip()
        title = (m.group(1) or "").strip()[:200]
        caps.append((num, title))
    if not caps:
        return "", ""
    if table_number_hint:
        for num, title in caps:
            if table_number_hint.lower() in num.lower():
                return num, title
    return caps[0]


def _section_heading(page_text: str) -> str:
    for ln in (page_text or "").splitlines()[:25]:
        s = ln.strip()
        if re.match(r"^\d+(?:\.\d+){0,3}\s+\S", s) and len(s) < 120:
            return s
    return ""


def detect_structural_tables(pg, page_num: int) -> list[TableCandidate]:
    out: list[TableCandidate] = []
    try:
        finder = pg.find_tables()
        tables = list(finder.tables if finder else [])
    except Exception:
        return out
    page_text = pg.get_text("text") or ""
    for i, tbl in enumerate(tables):
        try:
            rows = tbl.extract() or []
        except Exception:
            rows = []
        populated = _populated_rows(rows)
        if len(populated) < 2:
            continue
        bbox = tuple(tbl.bbox) if getattr(tbl, "bbox", None) else None
        sig = DetectionSignals(
            structural=True,
            methods=["fitz_find_tables"],
            structural_detail={
                "row_count": len(rows),
                "populated_rows": len(populated),
                "col_count": max(len(r) for r in populated),
                "empty_cell_ratio": round(_empty_cell_ratio(rows), 3),
            },
        )
        num, cap = _find_caption(page_text)
        sig.caption = bool(num or cap)
        if num:
            sig.methods.append("caption_regex")
        cand = TableCandidate(
            page=page_num,
            table_index=i,
            bbox=bbox,
            rows=rows,
            signals=sig,
            caption=cap,
            table_number=num,
            section_heading=_section_heading(page_text),
            page_text=page_text,
        )
        out.append(cand)
    return out


def detect_text_layout_table(pg, page_num: int) -> TableCandidate | None:
    page_text = pg.get_text("text") or ""
    ok, detail = _text_layout_score(page_text)
    if not ok:
        return None
    sig = DetectionSignals(text_layout=True, methods=["text_column_layout"], structural_detail=detail)
    num, cap = _find_caption(page_text)
    if num:
        sig.caption = True
        sig.methods.append("caption_regex")
    return TableCandidate(
        page=page_num,
        table_index=99,
        bbox=None,
        rows=[],
        signals=sig,
        caption=cap,
        table_number=num,
        section_heading=_section_heading(page_text),
        page_text=page_text,
    )


def enrich_clinical_signals(cand: TableCandidate) -> None:
    blob = f"{cand.caption} {cand.section_heading} {cand.page_text[:4000]}"
    hits = [name for rx, name in _CLINICAL_RE if rx.search(blob)]
    if hits:
        cand.signals.clinical_terminology = True
        cand.signals.methods.append("clinical_terminology")
        cand.signals.structural_detail["clinical_hits"] = hits


def detect_page_tables(pg, page_num: int, *, allow_ocr: bool = True) -> list[TableCandidate]:
    """All table candidates on one physical page."""
    scanned = _page_is_scanned(pg)
    page_text = pg.get_text("text") or ""
    ocr_conf: float | None = None
    if scanned and allow_ocr:
        ocr_text, ocr_conf = _try_local_ocr(pg)
        if ocr_text:
            page_text = ocr_text
    structural = detect_structural_tables(pg, page_num)
    for c in structural:
        if scanned:
            c.scanned_page = True
            if allow_ocr and page_text:
                c.signals.ocr_assisted = True
                c.signals.methods.append("tesseract_ocr")
                c.ocr_confidence = ocr_conf
        enrich_clinical_signals(c)
    if structural:
        return structural
    layout = detect_text_layout_table(pg, page_num)
    if layout:
        if scanned:
            layout.scanned_page = True
            layout.signals.ocr_assisted = bool(page_text)
        enrich_clinical_signals(layout)
        return [layout]
    if scanned:
        rev = TableCandidate(
            page=page_num,
            table_index=0,
            bbox=None,
            rows=[],
            signals=DetectionSignals(methods=["scanned_no_grid"], structural_detail={"scanned": True}),
            page_text=page_text[:500],
            scanned_page=True,
        )
        rev.signals.methods.append("review_required_scanned")
        return [rev]
    return []


def content_hash(rows: list[list[str]], caption: str) -> str:
    h = hashlib.sha256()
    h.update(caption.encode("utf-8", errors="replace"))
    for r in rows[:50]:
        h.update("|".join((c or "") for c in r).encode("utf-8", errors="replace"))
    return h.hexdigest()[:16]


def extract_table_references(text: str) -> list[str]:
    refs = []
    for m in _TABLE_REF_RE.finditer(text or ""):
        refs.append(m.group(0).strip())
    for m in re.finditer(r"(?i)\b(?:supplementary\s+)?table\s+(s?\d+|\d+(?:\.\d+)*)", text or ""):
        refs.append(m.group(0).strip())
    return list(dict.fromkeys(refs))
