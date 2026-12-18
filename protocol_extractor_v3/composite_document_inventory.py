"""Engine 1 – Composite document page inventory."""
from __future__ import annotations

import hashlib
import re

from composite_schemas import PageInventoryRow

_HEADER_PAGE_RE = re.compile(r"(?i)^\s*page\s+(\d+)\s+of\s+(\d+)")
_PROTO_NUM_RE = re.compile(
    r"(?i)(?:protocol\s+(?:number|no\.?|#)|study\s+(?:number|no\.?))\s*[:.]?\s*"
    r"([A-Z0-9][A-Z0-9\-/\.]{3,})")
_VER_RE = re.compile(r"(?i)\b(?:protocol\s+)?(version|amendment)\s+(\d+(?:\.\d+)?)")
_SAP_VER_RE = re.compile(r"(?i)\b(?:sap\s+)?(version|amendment)\s+(\d+(?:\.\d+)?)")
_DATE_RE = re.compile(
    r"(?i)\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{4})\b")
_CSP_RE = re.compile(r"(?i)clinical\s+study\s+protocol")
_SAP_TITLE_RE = re.compile(r"(?i)^\s*statistical\s+analysis\s+plan\b")
_SUPP_RE = re.compile(r"(?i)supplementary\s+appendix|lancet|doi\.org|table\s+s\d+\b")


def _content_hash(data: bytes) -> str:
    return hashlib.sha256(data or b"").hexdigest()[:16]


def _printed_page(footer_lines: str) -> str:
    m = _HEADER_PAGE_RE.search(footer_lines or "")
    return m.group(1) if m else ""


def _guess_type(head: str, body_sample: str) -> str:
    blob = f"{head}\n{body_sample}"
    if _SUPP_RE.search(blob):
        return "SUPPLEMENTARY_APPENDIX"
    if _SAP_TITLE_RE.search(head) or re.search(r"(?i)statistical analysis plan for", head):
        return "STATISTICAL_ANALYSIS_PLAN"
    if re.search(r"(?i)protocol amendment", head):
        return "PROTOCOL_AMENDMENT"
    if _CSP_RE.search(head) or re.search(r"(?i)study protocol", head):
        return "CLINICAL_PROTOCOL"
    if re.search(r"(?i)clinical study report", head):
        return "CLINICAL_STUDY_REPORT"
    return ""


class CompositeDocumentInventoryAgent:
    """Build page-level inventory for one physical PDF."""

    def run(self, pdf_bytes: bytes, *, source_document_id: str = "SRC-001") -> tuple[list[PageInventoryRow], str]:
        try:
            import fitz
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        except Exception:
            return [], _content_hash(pdf_bytes)
        rows: list[PageInventoryRow] = []
        for i in range(doc.page_count):
            page = doc[i]
            text = page.get_text("text") or ""
            lines = text.splitlines()
            head = "\n".join(lines[:8])
            foot = "\n".join(lines[-6:])
            imgs = len(page.get_images(full=True))
            tlen = len(text.strip())
            coverage = min(1.0, tlen / 1200.0) if tlen else 0.0
            pnum = ""
            m = _PROTO_NUM_RE.search("\n".join(lines[:40]))
            proto = m.group(1).strip() if m else ""
            ver = ""
            mv = _VER_RE.search(head) or _SAP_VER_RE.search(head)
            if mv:
                ver = f"{mv.group(1).lower()} {mv.group(2)}"
            date_s = ""
            md = _DATE_RE.search(head)
            if md:
                date_s = f"{md.group(1)} {md.group(2).title()} {md.group(3)}"
            dtype = _guess_type(head, text[:800])
            title = ""
            for ln in lines[:12]:
                if len(ln.strip()) > 25 and not ln.strip().lower().startswith("page "):
                    title = ln.strip()[:200]
                    break
            boundary = bool(
                _CSP_RE.search(head)
                or re.search(r"(?i)protocol amendment", head)
                or _SAP_TITLE_RE.search(head)
                or (_SUPP_RE.search(head) and i < 40)
            )
            rows.append(PageInventoryRow(
                source_document_id=source_document_id,
                physical_pdf_page=i + 1,
                printed_page_number=_printed_page(foot),
                page_text_length=tlen,
                image_count=imgs,
                text_coverage=round(coverage, 3),
                detected_header=head[:240],
                detected_footer=foot[:180],
                detected_document_title=title,
                detected_protocol_number=proto,
                detected_version=ver,
                detected_date=date_s,
                detected_document_type=dtype,
                boundary_candidate=boundary,
                extraction_status="OK" if tlen > 40 else ("SCANNED" if imgs else "LOW_TEXT"),
                confidence=0.85 if dtype else 0.4,
            ))
        doc.close()
        return rows, _content_hash(pdf_bytes)
