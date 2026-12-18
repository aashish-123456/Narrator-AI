"""Compare section signals in Document A vs Document B CSR PDFs (no LLM)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import fitz

SECTIONS = [
    ("1", r"TITLE\s+PAGE|Study\s+title"),
    ("2", r"SYNOPSIS|Synopsis"),
    ("4", r"LIST OF ABBREVIATIONS|Abbreviation"),
    ("5", r"ETHICS|Ethics"),
    ("6", r"INVESTIGATORS|Investigators"),
    ("7", r"INTRODUCTION|Introduction"),
    ("8", r"STUDY OBJECTIVES|Study Objectives"),
    ("9", r"INVESTIGATIONAL PLAN|Investigational Plan"),
    ("10", r"STUDY POPULATION|Study Population"),
    ("11", r"EFFICACY|Efficacy Evaluations"),
    ("12", r"SAFETY EVALUATION|Safety Evaluation"),
    ("13", r"DISCUSSION|Discussion"),
    ("14", r"TABLES, FIGURES|Tables, Figures"),
    ("15", r"REFERENCES"),
    ("16", r"APPENDICES"),
]

DEFECT_PATTERNS = [
    ("bad_lab_summary", r"haemoglobin|hemoglobin|six columns.*no data|no data rows are provided"),
    ("col_key_leak", r"\bcol2\b.*\bcol3\b"),
    ("title_todo", r"\[to be entered\]"),
    ("extraction_flag", r"Table could not be extracted"),
    ("toc_caption_leak", r"\.{5,}\s*\d+\s*$"),
]


def scan(path: Path) -> dict:
    doc = fitz.open(path)
    text_by_page = [(i + 1, (doc[i].get_text("text") or "")) for i in range(doc.page_count)]
    full = "\n".join(t for _, t in text_by_page)
    out = {
        "path": str(path),
        "pages": doc.page_count,
        "chars": len(full),
        "sections_first_page": {},
        "defects": {},
        "table_count_guess": len(re.findall(r"(?im)^\s*Table\s+[S\d]", full)),
    }
    for sec, pat in SECTIONS:
        for pn, t in text_by_page:
            if re.search(pat, t, re.I):
                out["sections_first_page"][sec] = pn
                break
    for name, pat in DEFECT_PATTERNS:
        pages = [pn for pn, t in text_by_page if re.search(pat, t, re.I | re.S)]
        out["defects"][name] = pages
    doc.close()
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print("Usage: python _section_compare_ab.py <doc_a.pdf> <doc_b.pdf>")
        return 2
    a, b = Path(argv[1]), Path(argv[2])
    sa, sb = scan(a), scan(b)
    print("Document A:", sa["path"], "pages", sa["pages"])
    print("Document B:", sb["path"], "pages", sb["pages"])
    print("\n--- Section first-hit page (A vs B) ---")
    for sec, _ in SECTIONS:
        pa, pb = sa["sections_first_page"].get(sec, "—"), sb["sections_first_page"].get(sec, "—")
        flag = "!" if pa != pb and pa != "—" and pb != "—" else " "
        print(f"{flag} §{sec:>2}: A p.{pa}  |  B p.{pb}")
    print("\n--- Defect pages (A) ---")
    for k, pages in sa["defects"].items():
        print(f"  {k}: {pages[:15]}{'…' if len(pages)>15 else ''} ({len(pages)})")
    print("\n--- Defect pages (B) ---")
    for k, pages in sb["defects"].items():
        print(f"  {k}: {pages[:15]}{'…' if len(pages)>15 else ''} ({len(pages)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))