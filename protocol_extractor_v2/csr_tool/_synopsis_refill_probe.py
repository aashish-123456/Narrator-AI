"""Quick probe: where does §2 synopsis refill spend time?"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CSR_SYNOPSIS_VERBATIM_TABLE", "1")
os.environ.setdefault("CSR_SYNOPSIS_FILL_TEMPLATE", "1")

import csr_export as ce


def tick(msg: str) -> None:
    print(f"[{time.time():.1f}] {msg}", flush=True)


def main() -> int:
    docx = ROOT.parent / "phase38_1" / "RAPIDE3_CORRECTED_CSR.docx"
    if not docx.is_file():
        print("missing", docx)
        return 2
    tick("preflight")
    ce._preflight_word_cleanup()
    tick("dispatch word")
    import win32com.client

    word = win32com.client.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        word.ScreenUpdating = False
        tick(f"open {docx.name}")
        t0 = time.time()
        doc = word.Documents.Open(str(docx.resolve()), ReadOnly=False)
        tick(f"opened in {time.time() - t0:.1f}s, tables={doc.Tables.Count}")
        idx = ce._heading_index(doc)
        tick(f"headings={len(idx)}")
        h = ce._find_heading(idx, lambda t: t.upper().strip() == "SYNOPSIS")
        end = ce._section_boundary(idx, h) if h else None
        if not h or not end:
            print("no synopsis")
            return 1
        lo, hi = h["para"].Range.End, end["para"].Range.Start
        tabs = ce._synopsis_tables_in_range(doc, lo, hi)
        tick(f"synopsis tables in §2: {len(tabs)}")
        for i, t in enumerate(tabs):
            tick(f"  table{i+1} rows={t.Rows.Count} cols try...")
        doc.Close(SaveChanges=False)
    finally:
        word.Quit()
    tick("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())