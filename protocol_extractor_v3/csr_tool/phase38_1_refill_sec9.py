"""Refill §9.1 / §9.2 / §9.3 in an existing CSR docx to match the 13 Nov export pattern."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("CSR_SOA_DUPLICATE_SECTIONS", "1")
os.environ.setdefault("CSR_SEC9_MATCH_13NOV", "1")

import csr_assembly as CA
import csr_builder
import csr_export as ce
import csr_synopsis
import pip_bridge
import study_package_gate as spg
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

    raw = proto.read_bytes()
    proto_result = pip_bridge.extract_pdf(raw, proto.name, force=False)
    sap_result = proto_result if spg._embeds_sap(proto_result) else None
    page = csr_builder.build_csr_title_page(proto_result, use_llm=False, use_llm_title=False)
    synopsis = csr_synopsis.build_csr_synopsis(
        proto_result, title_page=page, sap_result=sap_result, use_llm=False)
    soa = CA.schedule_of_assessments(proto_result)
    work = docx.parent / "_sec9_refill_tmp"
    work.mkdir(exist_ok=True)

    ce._preflight_word_cleanup()

    import win32com.client  # type: ignore

    word = win32com.client.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        word.ScreenUpdating = False
        print("Opening", docx, flush=True)
        doc = word.Documents.Open(str(docx.resolve()), ReadOnly=False)
        print("Refilling §9.1 / §9.2 / §9.3 (13 Nov pattern)...", flush=True)
        res = ce.refill_sec9_match_13nov(
            doc,
            page,
            proto_result,
            synopsis=synopsis,
            soa=soa,
            sap_doc=sap_result,
            out_dir=str(work),
        )
        doc.Save()
        doc.Close()
        print("placed:", res.get("placed"))
    finally:
        try:
            word.Quit()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_tool/phase38_1_refill_sec9")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())