"""Compare OpenRouter E2E DOCX vs reference CSR PDF."""
from __future__ import annotations

import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fitz

DOCX = ROOT / "csr_tool" / "Deucrictibant_openrouter_e2e.docx"
REF = Path(
    r"c:\Users\aashish\Downloads\A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744.pdf"
)


def docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return "".join((t.text or "") for t in root.iter(f"{ns}t"))


def docx_tables(path: Path) -> int:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return len(list(root.iter(f"{ns}tbl")))


def main() -> None:
    lines: list[str] = []
    w = lines.append

    ref = fitz.open(REF)
    ref_pages = ref.page_count
    ref_text = "\n".join(ref[i].get_text("text") for i in range(ref_pages))
    ref.close()

    new = docx_text(DOCX)
    w(f"DOCX: {DOCX.name} ({DOCX.stat().st_size:,} bytes)")
    w(f"Reference PDF: {ref_pages} pages, {len(ref_text):,} chars")
    w(f"New DOCX text: {len(new):,} chars, w:tbl count = {docx_tables(DOCX)}")
    w("")

    checks = [
        ("Table S1 in body", r"(?i)\btable\s+s1\b", ref_text, new),
        ("Table S6 (primary)", r"(?i)table\s+s6", ref_text, new),
        ("§14 tables section", r"(?i)tables, figures and graphs", ref_text, new),
        ("Pharvaris sponsor (synopsis)", r"Pharvaris", ref_text, new),
        ("Disposition results", r"(?i)disposition of (patients|subjects)", ref_text, new),
        ("TEAE / treatment-emergent", r"(?i)\bteae\b", ref_text, new),
        ("Primary efficacy endpoint narrative", r"(?i)primary.*efficacy", ref_text, new),
        ("Figure 1", r"(?i)\bfigure\s+1\b", ref_text, new),
    ]
    w("## Content presence (ref vs new)")
    for label, pat, rt, nt in checks:
        a, b = bool(re.search(pat, rt)), bool(re.search(pat, nt))
        w(f"- {'OK' if b else 'MISSING':7} {label}  (ref={'yes' if a else 'no'})")

    w("")
    w("## Structural gaps (from build log)")
    for issue in (
        "No '11.5.1 Analysis of Efficacy (+N table(s))' in export placed log",
        "No '14 Tables, Figures and Graphs (N tables)' in export placed log",
        "§10.1/§10.2 marked Not available — no disposition/deviation TLFs placed",
        "§12.2.2 'no source evidence' — AE incidence tables not placed",
        "§11.5.6 pending primary efficacy TLF — conclusions not tied to results",
        "0 figure caption hits — figure images likely dropped at export",
    ):
        w(f"- {issue}")

    out = ROOT / "csr_tool" / "_openrouter_docx_audit.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()