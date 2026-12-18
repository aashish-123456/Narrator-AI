"""Unified per-page table candidate discovery (structural + regions + layout + heuristic + OCR)."""
from __future__ import annotations

from dataclasses import dataclass, field

import study_package_gate as spg
from csr_exc import swallow
from tlf_table_detection import (
    TableCandidate,
    _text_layout_score,
    content_hash,
    detect_structural_tables,
    detect_page_tables,
)


@dataclass
class PageDiscoveryResult:
    physical_page: int
    structural: bool = False
    extraction_region: bool = False
    text_layout: bool = False
    text_heuristic: bool = False
    ocr_assisted: bool = False
    candidate_count: int = 0
    detection_status: str = "NO_TABLE"  # DETECTED | FALLBACK | REVIEW_REQUIRED | NO_TABLE
    unresolved_reason: str = ""
    methods: list[str] = field(default_factory=list)
    candidates: list[TableCandidate] = field(default_factory=list)


def _page_text_heuristic_hit(page_text: str) -> bool:
    return bool(spg._TLF_PAGE_RE.search(page_text or ""))


def _dedupe_candidates(cands: list[TableCandidate]) -> list[TableCandidate]:
    """Merge multi-method hits on same page; keep distinct table_index / bbox."""
    if not cands:
        return []
    by_key: dict[str, TableCandidate] = {}
    for c in cands:
        bbox_key = tuple(round(x, 1) for x in c.bbox) if c.bbox else (c.page, c.table_index)
        key = f"{c.page}:{c.table_index}:{bbox_key}"
        if key in by_key:
            prev = by_key[key]
            prev.signals.methods = list(dict.fromkeys(prev.signals.methods + c.signals.methods))
            if c.signals.structural:
                prev.signals.structural = True
            if c.signals.text_layout:
                prev.signals.text_layout = True
            if c.signals.ocr_assisted:
                prev.signals.ocr_assisted = True
            if c.rows and not prev.rows:
                prev.rows = c.rows
            continue
        by_key[key] = c
    # Collapse duplicate page-level layout/heuristic when structural exists on same page
    out = list(by_key.values())
    struct_pages = {c.page for c in out if c.signals.structural}
    merged: list[TableCandidate] = []
    for c in sorted(out, key=lambda x: (x.page, x.table_index)):
        if c.table_index >= 90 and c.page in struct_pages and not c.signals.structural:
            continue
        merged.append(c)
    return merged


def discover_page(
    pg,
    page_num: int,
    *,
    page_text: str | None = None,
    extraction_has_table: bool = False,
    allow_ocr: bool = True,
) -> PageDiscoveryResult:
    """All signals for one physical page; partial structural + fallback allowed."""
    res = PageDiscoveryResult(physical_page=page_num)
    text = page_text if page_text is not None else (pg.get_text("text") or "")

    batch = detect_page_tables(pg, page_num, allow_ocr=allow_ocr)
    for c in batch:
        res.candidates.append(c)
        if c.signals.structural:
            res.structural = True
            res.methods.append("fitz_find_tables")
        if c.signals.text_layout:
            res.text_layout = True
            res.methods.append("text_column_layout")
        if c.signals.ocr_assisted:
            res.ocr_assisted = True
            res.methods.append("tesseract_ocr")

    if extraction_has_table and not any(c.signals.methods == ["extraction_region"] for c in res.candidates):
        from tlf_table_detection import DetectionSignals

        res.extraction_region = True
        res.methods.append("extraction_region")
        res.candidates.append(
            TableCandidate(
                page=page_num,
                table_index=50,
                bbox=None,
                rows=[],
                signals=DetectionSignals(structural=True, methods=["extraction_region"]),
                page_text=text,
            )
        )

    if _page_text_heuristic_hit(text):
        res.text_heuristic = True
        if not res.structural:
            ok, detail = _text_layout_score(text)
            if not ok:
                from tlf_table_detection import DetectionSignals

                res.methods.append("text_heuristic_tlf_page_re")
                res.candidates.append(
                    TableCandidate(
                        page=page_num,
                        table_index=88,
                        bbox=None,
                        rows=[],
                        signals=DetectionSignals(
                            text_layout=False,
                            methods=["text_heuristic_tlf_page_re"],
                            structural_detail={"heuristic": True},
                        ),
                        page_text=text,
                    )
                )

    res.candidates = _dedupe_candidates(res.candidates)
    res.candidate_count = len(res.candidates)
    res.methods = list(dict.fromkeys(res.methods))

    if res.candidate_count == 0:
        if spg._page_has_detected_table(pg) is False and _page_text_heuristic_hit(text):
            res.detection_status = "FALLBACK"
            res.unresolved_reason = "heuristic_signal_no_structural_grid"
        else:
            res.detection_status = "NO_TABLE"
    elif res.structural:
        res.detection_status = "DETECTED"
    elif res.text_heuristic or res.text_layout or res.extraction_region:
        res.detection_status = "FALLBACK"
    else:
        res.detection_status = "REVIEW_REQUIRED"
        res.unresolved_reason = "scanned_or_weak_signals"

    return res


def discover_document(
    pdf_bytes: bytes,
    *,
    pages: list[int] | None = None,
    extraction_result=None,
    allow_ocr: bool = True,
) -> list[PageDiscoveryResult]:
    import fitz

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    n = doc.page_count
    ext_pages: dict[int, bool] = {}
    if extraction_result and getattr(extraction_result, "pages", None):
        try:
            from pip_bridge import visible_tables as _vt

            for pg in extraction_result.pages:
                pn = int(getattr(pg, "number", 0))
                ext_pages[pn] = any(_vt(pg.regions))
        except Exception as _csr_exc:
            swallow(_csr_exc, "tlf_page_discovery")

    heuristic_pages = set()
    try:
        for seg in spg._list_tlf_segments_text_heuristic(pdf_bytes):
            lo, hi = seg["pages"]
            for p in range(lo, hi + 1):
                heuristic_pages.add(p)
    except Exception as _csr_exc:
        swallow(_csr_exc, "tlf_page_discovery")

    scan_set = set(pages or [])
    scan_set |= set(spg.list_document_table_pages(pdf_bytes))
    scan_set |= heuristic_pages
    if not scan_set:
        scan_set = set(range(1, n + 1))

    results: list[PageDiscoveryResult] = []
    for p in sorted(scan_set):
        if p < 1 or p > n:
            continue
        pg = doc[p - 1]
        results.append(
            discover_page(
                pg,
                p,
                extraction_has_table=ext_pages.get(p, False),
                allow_ocr=allow_ocr,
            )
        )
    doc.close()
    return results


def all_candidates_from_discovery(page_results: list[PageDiscoveryResult]) -> list[TableCandidate]:
    out: list[TableCandidate] = []
    for pr in page_results:
        out.extend(pr.candidates)
    return _dedupe_candidates(out)
