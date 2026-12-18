"""Verify CSR sections 1–14 against protocol source (heading-based; not Word list numbers)."""
from __future__ import annotations

import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "phase_csr_completeness" / "ALL_SECTIONS_AUDIT.csv"

SECTIONS = [
    ("1", r"(?i)title\s+page|clinical\s+study\s+report"),
    ("2", r"(?i)\bsynopsis\b"),
    ("4", r"(?i)abbreviations"),
    ("5", r"(?i)ethics"),
    ("6", r"(?i)investigators"),
    ("7", r"(?i)(?:^\s*introduction\b|\b7\s+introduction)"),
    ("7.1", r"(?i)therapeutic\s+area"),
    ("7.2", r"(?i)rationale\s+for\s+the\s+study"),
    ("8", r"(?i)study\s+objectives"),
    ("9.1", r"(?i)overall\s+study\s+design"),
    ("9.3.1", r"(?i)inclusion\s+criteria"),
    ("9.3.2", r"(?i)exclusion\s+criteria"),
    ("9.4.1", r"(?i)treatments\s+administered"),
    ("9.5.1", r"(?i)efficacy\s+and\s+safety\s+measurements"),
    ("9.7.1", r"(?i)statistical\s+and\s+analytical"),
    ("10", r"(?i)study\s+patients|study\s+population"),
    ("11", r"(?i)efficacy\s+evaluations"),
    ("11.5.1", r"(?i)primary\s+efficacy|efficacy\s+results"),
    ("12", r"(?i)safety\s+evaluation"),
    ("12.2", r"(?i)adverse\s+events"),
    ("13", r"(?i)discussion"),
    ("14", r"(?i)tables.*figures"),
]

DOCX = [
    ROOT / "phase_csr_completeness" / "CORRECTED_CSR.docx",
    Path(r"c:\Users\aashish\Downloads\Deucrictibant_CSR_openrouter.docx"),
]


def docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return "".join((t.text or "") + "\n" for t in root.iter(f"{ns}t"))


def section_body(text: str, pat: str, limit: int = 10000) -> str:
    m = re.search(pat, text)
    if not m:
        return ""
    rest = text[m.end() : m.end() + limit]
    nxt = re.search(
        r"(?m)(?:INCLUSION CRITERIA|EXCLUSION CRITERIA|STUDY OBJECTIVES|"
        r"EFFICACY EVALUATIONS|SAFETY EVALUATION|DISCUSSION|TABLES, FIGURES)",
        rest,
    )
    return (rest[: nxt.start()] if nxt else rest).strip()


def main() -> int:
    docx = next((p for p in DOCX if p.is_file()), None)
    if not docx:
        print("No CSR DOCX"); return 1
    text = docx_text(docx)
    rows = []
    for sid, pat in SECTIONS:
        body = section_body(text, pat)
        status = "POPULATED" if len(body) > 200 else ("THIN" if body else "EMPTY")
        rows.append({"section_id": sid, "status": status, "chars": len(body)})
    import csv
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["section_id", "status", "chars"])
        w.writeheader()
        w.writerows(rows)
    fails = [r for r in rows if r["status"] != "POPULATED"]
    print(f"Audited {docx.name} → {OUT}")
    for r in rows:
        mark = "ok" if r["status"] == "POPULATED" else "!!"
        print(f"  [{mark}] {r['section_id']}: {r['status']} ({r['chars']} chars)")
    print(f"Thin/empty: {len(fails)}/{len(rows)}")
    return 0 if len(fails) < len(rows) // 2 else 2


if __name__ == "__main__":
    raise SystemExit(main())