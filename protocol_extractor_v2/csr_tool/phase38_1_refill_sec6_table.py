"""Refill only §6 Table II in an existing CSR docx (fast; no full fill_template)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import csr_builder
import csr_export as ce
import csr_sections_56 as s56
import pip_bridge


def main() -> int:
    docx = Path(
        sys.argv[1]
        if len(sys.argv) > 1
        else ROOT.parent / "phase38_1" / "RAPIDE3_CORRECTED_CSR.docx"
    )
    proto = Path(
        sys.argv[2]
        if len(sys.argv) > 2
        else r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf"
    )
    if not docx.is_file() or not proto.is_file():
        print("Missing docx or protocol", file=sys.stderr)
        return 2

    r = pip_bridge.extract_pdf(proto.read_bytes(), proto.name, force=False)
    page = csr_builder.build_csr_title_page(r, use_llm=False, use_llm_title=False)
    personnel = s56.merge_section6_personnel(page, r, use_llm=False)
    personnel = ce._prepare_sec6_personnel(personnel, [{"kind": "protocol", "result": r}])
    sp = (page.get("sponsors").value if page.get("sponsors") else "") or ""

    import win32com.client  # type: ignore

    word = win32com.client.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        doc = word.Documents.Open(str(docx.resolve()), ReadOnly=False)
        n = ce._fill_personnel_table(doc, personnel, sp)
        doc.Save()
        doc.Close()
        print("Filled %d cell(s) in §6 Table II" % n)
    finally:
        word.Quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())