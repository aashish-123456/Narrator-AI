"""Insert §9.3 lead paragraph only (13 Nov wording; no PDF extract)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import csr_export as ce
from csr_exc import swallow

SEC93_LEAD = (
    "The study population comprised patients meeting the protocol's eligibility criteria "
    "who satisfied all of the inclusion criteria and none of the exclusion criteria. "
    "The full eligibility criteria are given in Sections 9.3.1 and 9.3.2."
)


def main() -> int:
    docx = Path(
        sys.argv[1]
        if len(sys.argv) > 1
        else ROOT.parent / "phase38_1" / "RAPIDE3_CORRECTED_CSR.docx"
    )
    if not docx.is_file():
        print("Missing docx", file=sys.stderr)
        return 2

    ce._preflight_word_cleanup()
    import win32com.client  # type: ignore

    html = ce._write_tmp_html(ce._introduction_html(SEC93_LEAD))
    word = win32com.client.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        word.ScreenUpdating = False
        doc = word.Documents.Open(str(docx.resolve()), ReadOnly=False)
        idx = ce._heading_index(doc)
        h = ce._find_heading(idx, lambda t: t.upper().strip() == "SELECTION OF STUDY POPULATION")
        if h is None:
            print("§9.3 heading not found", file=sys.stderr)
            return 1
        end = ce._content_end_para(idx, h)
        if end is None:
            print("§9.3 boundary not found", file=sys.stderr)
            return 1
        ce._replace_between(doc, h["para"], end, html)
        doc.Save()
        doc.Close()
        print("§9.3 lead inserted")
    finally:
        try:
            word.Quit()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_tool/phase38_1_refill_sec93_only")
    try:
        import os

        os.remove(html)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/phase38_1_refill_sec93_only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())