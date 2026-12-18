"""Refill §2 Synopsis tables in an existing CSR docx (template tables + protocol verbatim)."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("CSR_SYNOPSIS_VERBATIM_TABLE", "1")
os.environ.setdefault("CSR_SYNOPSIS_FILL_TEMPLATE", "1")
os.environ.setdefault("CSR_SYNOPSIS_TABLE1_BACKFILL", "0")
os.environ.setdefault("CSR_SYNOPSIS_TABLE2_MODE", "template")
os.environ.setdefault("CSR_SYNOPSIS_HEADING_PARAS", "600")

import csr_builder
import csr_export as ce
import csr_synopsis
import pip_bridge
from csr_exc import swallow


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

    t0 = time.time()
    r = pip_bridge.extract_pdf(proto.read_bytes(), proto.name, force=False)
    page = csr_builder.build_csr_title_page(r, use_llm=False, use_llm_title=False)
    synopsis = csr_synopsis.build_csr_synopsis(r, title_page=page, use_llm=False)
    print(f"protocol+synopsis ready ({time.time() - t0:.1f}s)", flush=True)

    ce._preflight_word_cleanup()
    import win32com.client  # type: ignore

    word = win32com.client.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        word.ScreenUpdating = False
        doc = word.Documents.Open(str(docx.resolve()), ReadOnly=False)
        print(f"docx open ({time.time() - t0:.1f}s)", flush=True)
        idx = ce._heading_index(doc, ce._synopsis_heading_index_limit())
        h = ce._find_heading(idx, lambda t: t.upper().strip() == "SYNOPSIS")
        end = ce._section_end_para(ce._section_boundary(idx, h) if h else None)
        if h is None or end is None:
            print("§2 SYNOPSIS not found", file=sys.stderr)
            return 1
        ce._clear_synopsis_body_keep_tables(doc, h["para"], end)
        n = ce._populate_synopsis_template_tables(doc, synopsis, h_entry=h, end_para=end)
        lo, hi = h["para"].Range.End, end.Range.Start
        try:
            for t in ce._synopsis_tables_in_range(doc, lo, hi):
                try:
                    t.Rows(1).HeadingFormat = False
                    t.Rows.AllowBreakAcrossPages = True
                except Exception as _csr_exc:
                    swallow(_csr_exc, "csr_tool/phase38_1_refill_synopsis")
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_tool/phase38_1_refill_synopsis")
        doc.Save()
        doc.Close()
        print(f"§2 Synopsis refilled ({n} cells, {time.time() - t0:.1f}s total)")
    finally:
        try:
            word.Quit()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_tool/phase38_1_refill_synopsis")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())