"""Full CSR E2E: content + Word + PDF (same stack as Composer export)."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
os.environ.setdefault("CSR_EXPORT_PDF", "1")
os.environ.pop("CSR_FAST_BUILD", None)

import csr_build_timing as cbt
import csr_export as ce
import csr_speed as cs
from csr_tool.build_reference_csr import (
    ATT,
    PROTO,
    TLF,
    _audit_docx,
    extract_package,
)
import csr_assembly as CA
import csr_sections_56 as s56
import evidence_router as er
from csr_exc import swallow


def main() -> int:
    cs.ensure_full_quality_steps()
    cs.apply_build_env()
    t0 = time.time()
    content_t = cbt.BuildTimer("CSR content")
    export_t = cbt.BuildTimer("CSR Word export")

    pkg, page, items, figs, synopsis, objectives, soa, dropped = extract_package(
        PROTO, tlf_path=TLF if TLF.is_file() else None)
    content_t.mark("extract_package_done", tables=len(items))
    if objectives is None or not (getattr(objectives, "markdown", "") or "").strip():
        objectives = CA.objectives_content(pkg[0]["result"])
    sec5_subs = s56.extract_section5_subs(pkg[0]["result"], page, use_llm=False)
    personnel = s56.extract_section6_personnel(page, pkg[0]["result"])
    abbr_rows = CA.abbreviations_table([pkg[0]["result"]])
    centres = None
    try:
        centres = CA.enrolling_centres(pkg[1]["result"]) if len(pkg) > 1 else None
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/_e2e_full_pdf")
    study_ctx = getattr(page, "study_context", None)
    section_bundles = {}
    try:
        section_bundles = cs.run_bundle_tasks([
            ("9", lambda: er.build_section9_bundles(items, figs, study_ctx=study_ctx)),
            ("12", lambda: er.build_section12_bundles(items, figs, study_ctx=study_ctx)),
            ("11.5", lambda: {"11.5": er.build_section_11_5_bundle(items, figs, study_ctx=study_ctx)}),
        ])
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/_e2e_full_pdf")
    content_t.mark("content_done")
    cbt.write_report(content_t)

    import tempfile
    outdir = tempfile.mkdtemp(prefix="e2e_csr_")
    dl_docx = Path.home() / "Downloads" / f"A_Phase_3_Deucrictibant_CSR_{time.strftime('%Y%m%d_%H%M%S')}.docx"
    dl_pdf = dl_docx.with_suffix(".pdf")

    res = ce.fill_template(
        ce.DEFAULT_TEMPLATE, page, items, "Deucrictibant_E2E", outdir,
        synopsis=synopsis, objectives=objectives, soa=soa,
        sec5_subs=sec5_subs, personnel=personnel, abbr_rows=abbr_rows, centres=centres,
        figures=figs, section_bundles=section_bundles, package_docs=pkg,
        export_pdf=True,
    )
    export_t.mark("fill_template", placed=len(res.get("placed") or []))
    docx = Path(res.get("docx") or "")
    pdf = Path(res.get("pdf") or "")
    if not docx.is_file():
        print("FAIL: no docx", file=sys.stderr)
        return 2
    import shutil
    shutil.copy2(docx, dl_docx)
    if pdf.is_file():
        shutil.copy2(pdf, dl_pdf)
    else:
        pdf_path = ce.export_pdf_from_docx(str(docx), str(dl_pdf))
        pdf = Path(pdf_path) if pdf_path else Path()
    export_t.mark("copy_downloads")
    cbt.merge_content_and_export_timing(export_t)

    doc_audit = _audit_docx(dl_docx)
    pdf_ok = pdf.is_file() and pdf.stat().st_size > 50_000
    report = {
        "wall_s": round(time.time() - t0, 1),
        "content_s": content_t.total_s,
        "export_s": export_t.total_s,
        "e2e_s": round(content_t.total_s + export_t.total_s, 1),
        "docx": str(dl_docx),
        "pdf": str(pdf) if pdf.is_file() else None,
        "docx_audit": doc_audit,
        "pdf_bytes": pdf.stat().st_size if pdf_ok else 0,
        "dropped_tables": len(dropped),
        "placed": len(res.get("placed") or []),
        "ok": pdf_ok and doc_audit.get("bytes", 0) > 100_000,
    }
    out = ROOT / "csr_tool" / "_e2e_full_pdf_report.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())