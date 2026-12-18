"""Engine 8 – Table/figure registry (Phase C)."""
from __future__ import annotations

import re

_TABLE_S_RE = re.compile(r"(?im)^\s*(?:supplementary\s+)?table\s+s(\d+)\b")


def scan_supplementary_table_ids(pdf_bytes: bytes, page_lo: int, page_hi: int) -> list[str]:
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        found = set()
        for p in range(max(0, page_lo - 1), min(page_hi, doc.page_count)):
            for m in _TABLE_S_RE.finditer(doc[p].get_text("text") or ""):
                found.add(f"Table S{m.group(1)}")
        doc.close()
        return sorted(found, key=lambda x: int(re.search(r"\d+", x).group()))
    except Exception:
        return []
