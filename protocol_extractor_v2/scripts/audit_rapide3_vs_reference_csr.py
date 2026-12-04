"""Compare generated CSR DOCX vs reference PDF (structural smoke test)."""
from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

REF = Path(
    r"C:\Users\aashish\Downloads\A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744.pdf"
)
DOCX = [
    Path(r"c:\Users\aashish\Downloads\Deucrictibant_CSR_openrouter.docx"),
    Path(__file__).resolve().parents[1] / "phase_csr_completeness" / "CORRECTED_CSR.docx",
    Path(__file__).resolve().parents[1] / "csr_tool" / "Deucrictibant_reference_build.docx",
]


def docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return "".join((t.text or "") + "\n" for t in root.iter(f"{ns}t"))


def pdf_text(path: Path) -> str:
    import fitz
    d = fitz.open(path)
    return "\n".join(d[i].get_text("text") for i in range(len(d)))


def inc_count(text: str) -> int:
    m = re.search(r"(?is)INCLUSION CRITERIA.*?(?=EXCLUSION CRITERIA)", text)
    if not m:
        return 0
    block = m.group(0)
    return len(re.findall(r"(?m)^\s*\d+\.", block))


def main() -> int:
    docx = next((p for p in DOCX if p.is_file()), None)
    if not docx:
        print("No DOCX found"); return 1
    if not REF.is_file():
        print(f"Reference missing: {REF}"); return 1
    dtxt = docx_text(docx)
    ptxt = pdf_text(REF)
    rows = [
        ("PHA022121-C306 in DOCX", "PHA022121-C306" in dtxt),
        ("INCLUSION CRITERIA heading in DOCX", "INCLUSION CRITERIA" in dtxt.upper()),
        ("Numbered inclusion items DOCX", inc_count(dtxt) >= 10),
        ("Reference inclusion items (PDF)", inc_count(ptxt) >= 10),
        ("Table S* in DOCX", len(re.findall(r"(?i)Table\s+S\d+", dtxt)) >= 5),
        ("DOCX chars", len(dtxt) > 250_000),
        ("Reference PDF chars", len(ptxt) > 250_000),
    ]
    print(f"DOCX: {docx} ({docx.stat().st_size:,} bytes)")
    print(f"REF:  {REF.name}")
    for name, ok in rows:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    return 0 if all(ok for _, ok in rows[:4]) else 2


if __name__ == "__main__":
    raise SystemExit(main())