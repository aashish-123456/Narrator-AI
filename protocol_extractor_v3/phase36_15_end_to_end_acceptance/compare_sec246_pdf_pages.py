"""Map §2–§6 to PDF page ranges and diff text between two CSR PDFs."""
from __future__ import annotations

import difflib
import hashlib
import re
import sys
from pathlib import Path

try:
    import fitz
except ImportError:
    fitz = None  # type: ignore


def page_texts(pdf: Path) -> list[str]:
    doc = fitz.open(pdf)
    pages = [(i + 1, doc[i].get_text("text") or "") for i in range(doc.page_count)]
    doc.close()
    return pages


def find_page(pages: list[tuple[int, str]], pattern: str) -> int | None:
    rx = re.compile(pattern, re.I | re.M)
    for num, txt in pages:
        if rx.search(txt):
            return num
    return None


def section_pages(pages: list[tuple[int, str]]) -> dict[str, tuple[int, int]]:
    marks = {
        "2": r"^\s*2\s*\n\s*SYNOPSIS|\bSYNOPSIS\b",
        "4": r"LIST OF ABBREVIATIONS",
        "5": r"ETHICS AND REGULATORY APPROVAL",
        "6": r"INVESTIGATORS AND STUDY ADMINISTRATIVE STRUCTURE",
        "7": r"^\s*7\s*\n\s*INTRODUCTION|\bINTRODUCTION\b",
    }
    starts = {k: find_page(pages, v) for k, v in marks.items()}
    out: dict[str, tuple[int, int]] = {}
    order = ["2", "4", "5", "6", "7"]
    for i, sec in enumerate(order[:-1]):
        s = starts.get(sec)
        nxt = starts.get(order[i + 1])
        if s and nxt and nxt > s:
            out[sec] = (s, nxt - 1)
    if starts.get("6") and starts.get("7"):
        out["6"] = (starts["6"], starts["7"] - 1)
    return out


def concat_range(pages: list[tuple[int, str]], lo: int, hi: int) -> str:
    chunks = []
    for num, txt in pages:
        if lo <= num <= hi:
            chunks.append(f"--- page {num} ---\n{txt.strip()}")
    return "\n\n".join(chunks)


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def main() -> int:
    if fitz is None or len(sys.argv) < 3:
        print("Usage: compare_sec246_pdf_pages.py <before.pdf> <after.pdf>")
        return 2
    before, after = Path(sys.argv[1]), Path(sys.argv[2])
    pb, pa = page_texts(before), page_texts(after)
    ranges_b, ranges_a = section_pages(pb), section_pages(pa)
    lines = [
        f"Before PDF: {before.name} ({len(pb)} pages)",
        f"After PDF:  {after.name} ({len(pa)} pages)",
        "",
    ]
    for sec in ("2", "4", "5", "6"):
        lines.append(f"=== Section {sec} (PDF pages) ===")
        rb, ra = ranges_b.get(sec), ranges_a.get(sec)
        lines.append(f"  page range before: {rb}")
        lines.append(f"  page range after:  {ra}")
        if not rb or not ra:
            lines.append("  (could not map pages)")
            lines.append("")
            continue
        tb = concat_range(pb, rb[0], rb[1])
        ta = concat_range(pa, ra[0], ra[1])
        lines.append(f"  chars before/after: {len(tb)} / {len(ta)}")
        if tb == ta:
            lines.append(f"  TEXT: IDENTICAL (sha {sha(tb)})")
        else:
            lines.append(f"  TEXT: CHANGED (sha {sha(tb)} vs {sha(ta)})")
            diff = list(difflib.unified_diff(
                tb.splitlines(), ta.splitlines(), lineterm="", n=1))
            cap = 35
            if len(diff) > cap:
                lines.extend("  " + d for d in diff[:cap])
                lines.append(f"  ... ({len(diff) - cap} more diff lines)")
            else:
                lines.extend("  " + d for d in diff)
        lines.append("")
    out = before.parent / "SECTION_246_PDF_PAGE_DIFF.txt"
    text = "\n".join(lines)
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"\nWrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
