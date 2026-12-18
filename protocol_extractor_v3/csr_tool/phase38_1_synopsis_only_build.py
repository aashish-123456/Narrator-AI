"""§2 synopsis-only Word build — latest-amendment protocol (Amendment 4.1) + template Table 2."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT.parent / "phase38_1"
PROTO = Path(
    r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, Placebo-controlled, "
    r"Cross-over Study of Oral Deucrictibant.pdf"
)
TEMPLATE = Path(r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_03.12.2026.doc")

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "pip-platform" / "apps" / "api"))

os.environ.setdefault("CSR_SYNOPSIS_VERBATIM_TABLE", "1")
os.environ.setdefault("CSR_SYNOPSIS_FILL_TEMPLATE", "1")
os.environ.setdefault("CSR_SYNOPSIS_TABLE1_MODE", "ich")
os.environ.setdefault("CSR_SYNOPSIS_TABLE1_BACKFILL", "1")
os.environ.setdefault("CSR_SYNOPSIS_TABLE2_MODE", "template")
os.environ.setdefault("CSR_SYNOPSIS_VERBATIM", "1")
os.environ.setdefault("CSR_SYNOPSIS_TABLE2_LLM", "1")
os.environ["CSR_SYNOPSIS_TABLE1_LLM"] = "0"
os.environ.setdefault("CSR_SYNOPSIS_TABLE1_USE_HTML", "0")
os.environ.setdefault("CSR_SYNOPSIS_STRUCTURED", "0")
os.environ.setdefault("CSR_SYNOPSIS_NATIVE_TABLES", "0")
os.environ.setdefault("CSR_SYNOPSIS_HEADING_PARAS", "600")
os.environ.setdefault("CSR_SYNOPSIS_METHODOLOGY_FULL", "1")

import csr_builder  # noqa: E402
import csr_export as ce  # noqa: E402
import csr_synopsis  # noqa: E402
import pip_bridge  # noqa: E402
from csr_exc import swallow


def _extract_synopsis_tables(docx: Path) -> dict:
    import zipfile
    from xml.etree import ElementTree as ET

    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

    def pt(el):
        return "".join((t.text or "") + (t.tail or "") for t in el.iter(W + "t"))

    root = ET.fromstring(zipfile.ZipFile(docx).read("word/document.xml"))
    body = root.find(W + "body")
    in_syn = False
    tables: list[list[list[str]]] = []
    for ch in body:
        tag = ch.tag.split("}")[-1]
        if tag == "p":
            if pt(ch).strip().upper() == "SYNOPSIS":
                in_syn = True
                continue
            if in_syn and pt(ch).strip().upper() == "INTRODUCTION":
                break
        elif tag == "tbl" and in_syn:
            rows = []
            for tr in ch.findall(W + "tr"):
                rows.append([pt(tc).strip() for tc in tr.findall(W + "tc")])
            if rows:
                tables.append(rows)
    return {"synopsis_table_count": len(tables), "tables": tables[:2]}


def main() -> int:
    if subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq WINWORD.EXE"],
        capture_output=True,
        text=True,
    ).stdout.count("WINWORD.EXE"):
        print("Close Microsoft Word and re-run.")
        return 4

    if not PROTO.is_file():
        print("Missing protocol:", PROTO)
        return 2
    if not TEMPLATE.is_file():
        print("Missing CSR template:", TEMPLATE)
        return 2

    t0 = time.perf_counter()
    proto = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name, force=False)
    prov = csr_synopsis.synopsis_amendment_provenance(proto)
    page = csr_builder.build_csr_title_page(proto, use_llm=False, use_llm_title=False)
    synopsis = csr_synopsis.build_csr_synopsis(proto, title_page=page, use_llm=True)
    ov = csr_synopsis.load_synopsis_overrides()
    if ov["fields"] or ov["table2"]:
        synopsis = csr_synopsis.apply_synopsis_overrides(synopsis, ov)
        print(
            "Synopsis overrides:",
            f"{len(ov['fields'])} field(s), {len(ov['table2'])} Table 2 value(s)",
        )
    amend = (prov.get("amendment_number") or "").strip()
    label = (getattr(synopsis, "synopsis_amendment_label", "") or "").strip()
    if amend != "4.1":
        print(f"WARN: expected Amendment 4.1, got {amend!r}")
    if "4.1" not in label:
        print("FAIL: synopsis not anchored to Amendment 4.1:", label)
        return 1

    rows1 = ce._synopsis_rows_from_syn(synopsis)
    rows2 = ce._synopsis_table2_template_rows(synopsis)
    print(f"Synopsis ({time.perf_counter() - t0:.1f}s): {label}")
    print(f"  Table1 protocol rows={len(rows1)}  Table2 template rows={len(rows2)}")

    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_docx = OUT / f"SYNOPSIS_ONLY_BUILD_{stamp}.docx"

    ce._preflight_word_cleanup()
    import win32com.client  # type: ignore

    word = win32com.client.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    n_cells = 0
    try:
        word.ScreenUpdating = False
        doc = word.Documents.Open(str(TEMPLATE.resolve()), ReadOnly=False)
        doc.SaveAs2(str(out_docx.resolve()), FileFormat=16)
        idx = ce._heading_index(doc, ce._synopsis_heading_index_limit())
        h = ce._find_heading(idx, lambda t: t.upper().strip() == "SYNOPSIS")
        end = ce._synopsis_section_end_para(idx, h) if h else None
        if h is None or end is None:
            print("§2 SYNOPSIS not found in", out_docx)
            return 1
        n_cells = ce._populate_synopsis_template_tables(
            doc, synopsis, h_entry=h, end_para=end, idx=idx
        )
        ce._format_synopsis_word_tables(doc, h, end)
        doc.Save()
        doc.Close()
        try:
            ce._patch_docx_synopsis_table_layout(out_docx)
        except Exception as exc:
            print("WARN: synopsis column layout patch:", exc)
        try:
            ce._patch_docx_synopsis_word_typography(out_docx)
        except Exception as exc:
            print("WARN: synopsis typography patch:", exc)
    finally:
        try:
            word.Quit()
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_tool/phase38_1_synopsis_only_build")

    elapsed = time.perf_counter() - t0
    extracted = _extract_synopsis_tables(out_docx)
    report = {
        "docx": str(out_docx),
        "template": str(TEMPLATE),
        "build_seconds": round(elapsed, 1),
        "synopsis_source": label,
        "amendment_number": amend,
        "amendment_provenance": prov,
        "cells_filled": n_cells,
        "table1_row_count": len(rows1),
        "table2_template_preview": [(a, (b or "")[:120]) for a, b in rows2],
        "word_synopsis_tables": {
            "t1_rows": len(extracted["tables"][0]) if extracted.get("tables") else 0,
            "t2_labels": [r[0] for r in extracted["tables"][1]] if len(extracted.get("tables") or []) > 1 else [],
        },
    }
    report_path = OUT / f"SYNOPSIS_ONLY_BUILD_{stamp}.json"
    report_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    print(f"Wrote {out_docx} ({elapsed:.1f}s, {n_cells} cells filled)")
    print(f"Report: {report_path}")
    t2 = extracted["tables"][1] if len(extracted.get("tables") or []) > 1 else []
    if t2:
        print("Table2 in Word:", [r[0] for r in t2])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())