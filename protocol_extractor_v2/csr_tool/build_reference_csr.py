"""Build Deucrictibant CSR (OpenRouter) and copy to Downloads like the reference deliverable."""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
os.environ.setdefault("CSR_LLM_PROVIDER", "openrouter")
os.environ.setdefault("OPENROUTER_MODEL", "google/gemma-4-31b-it")
os.environ["CSR_CLAUDE_REVIEW"] = "0"
os.environ.setdefault("CSR_EARLY_TLF_PLACEMENT", "1")
os.environ.setdefault("CSR_USE_LLM", "0")
# Isolated SQLite per CLI build — avoids "database is locked" vs Streamlit / parallel builds.
if os.environ.get("CSR_ISOLATED_PIP_DB", "1").strip().lower() in ("1", "true", "yes", "on"):
    _dbdir = ROOT / "var" / "cli_build_dbs"
    _dbdir.mkdir(parents=True, exist_ok=True)
    os.environ["DATABASE_URL"] = f"sqlite:///{(_dbdir / f'pip_build_{os.getpid()}_{int(time.time())}.db').as_posix()}"

OUT_DOCX = Path(
    os.environ.get(
        "CSR_OUTPUT_DOCX",
        r"c:\Users\aashish\Downloads\Deucrictibant_CSR_openrouter.docx",
    )
)
PHASE_OUT = ROOT / "phase_csr_completeness" / "CORRECTED_CSR.docx"
ATT = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
)
PROTO = ATT / "A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf"
TLF = ATT / "Tables_and_figures.pdf"

import csr_assembly as CA  # noqa: E402
import csr_builder  # noqa: E402
import csr_export as ce  # noqa: E402
import csr_sections_56 as s56  # noqa: E402
import evidence_router as er  # noqa: E402
import study_package_gate as spg  # noqa: E402
from csr_tool.csr_build_package import extract_package  # noqa: E402


def _audit_docx(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    text = "".join((t.text or "") for t in root.iter(f"{ns}t"))
    tbl = len(list(root.iter(f"{ns}tbl")))
    return {
        "bytes": path.stat().st_size,
        "chars": len(text),
        "w_tbl": tbl,
        "table_s": len(re.findall(r"(?i)\bTable\s+S\d+", text)),
        "has_pha": "PHA022121-C306" in text,
        "inc_nums": len(re.findall(r"(?i)inclusion criteria.{0,200}?\d+[\.)]", text)),
    }


def main() -> int:
    import csr_speed as cs

    # SLA / timing scripts must not skip summaries via a stray CSR_FAST_BUILD=1 in the shell.
    os.environ.pop("CSR_FAST_BUILD", None)
    cs.ensure_full_quality_steps()
    _mode = cs.apply_build_env()
    print(
        f"Build mode: {_mode} ({cs.optimized_build_caption() if _mode == 'optimized' else cs.fast_build_caption()})",
        flush=True,
    )
    t0 = time.time()
    print("Building package (protocol + TLF, summaries, synopsis)…", flush=True)
    def _progress(stage, msg):
        label = f"{stage:.0%}" if isinstance(stage, (int, float)) else str(stage)
        print(f"  {label} {msg}", flush=True)

    import csr_build_timing as cbt

    _export_timer = cbt.BuildTimer("CLI Word export")
    pkg, page, items, figs, synopsis, objectives, soa, dropped = extract_package(
        PROTO, tlf_path=TLF if TLF.is_file() else None,
        progress=_progress,
    )
    print(f"Tables: {len(items)} (dropped {len(dropped)}), figures: {len(figs)}", flush=True)
    _export_timer.mark("extract_package_done", tables=len(items))
    proto_res = pkg[0]["result"]
    tlf_res = pkg[1]["result"] if len(pkg) > 1 else None
    if objectives is None or not (getattr(objectives, "markdown", "") or "").strip():
        try:
            objectives = CA.objectives_content(proto_res)
        except Exception:
            pass
    sec5_subs = s56.extract_section5_subs(proto_res, page, use_llm=False)
    personnel = s56.extract_section6_personnel(page, proto_res)
    all_docs = [proto_res] + ([tlf_res] if tlf_res is not None else [])
    abbr_rows = CA.abbreviations_table(all_docs)
    centres = None
    try:
        centres = CA.enrolling_centres(tlf_res) if tlf_res is not None else None
    except Exception:
        centres = None
    study_ctx = getattr(page, "study_context", None)
    section_bundles: dict = {}
    try:
        def _sec9():
            return er.build_section9_bundles(items, figs, study_ctx=study_ctx)

        def _sec12():
            return er.build_section12_bundles(items, figs, study_ctx=study_ctx)

        def _sec115():
            return {"11.5": er.build_section_11_5_bundle(items, figs, study_ctx=study_ctx)}

        section_bundles = cs.run_bundle_tasks([
            ("9", _sec9),
            ("12", _sec12),
            ("11.5", _sec115),
        ])
    except Exception:
        pass
    sec981 = ""
    try:
        sec981 = csr_builder.extract_sec981_protocol_text(proto_res, title_page=page) or ""
    except Exception:
        pass
    rep = (pkg[0].get("protocol_version_report") or {}) if pkg else {}
    if not sec981.strip():
        try:
            sec981 = spg.amendment_statement(rep) or ""
        except Exception:
            pass
    outdir = tempfile.mkdtemp(prefix="ref_csr_")
    print(
        f"Workers: table={os.environ.get('CSR_TABLE_WORKERS')} "
        f"figure={os.environ.get('CSR_FIGURE_WORKERS')} "
        f"llm_conc={os.environ.get('CSR_LLM_CONCURRENCY')}",
        flush=True,
    )
    res = ce.fill_template(
        ce.DEFAULT_TEMPLATE, page, items, "Deucrictibant_reference_openrouter", outdir,
        synopsis=synopsis, objectives=objectives, soa=soa, sec981=sec981 or None,
        sec5_subs=sec5_subs, personnel=personnel, abbr_rows=abbr_rows, centres=centres,
        figures=figs, section_bundles=section_bundles, package_docs=pkg, export_pdf=False,
    )
    _export_timer.mark("fill_template", placed=len(res.get("placed") or []))
    docx = Path(res.get("docx") or "")
    if not docx.is_file():
        print("Export failed — no DOCX", file=sys.stderr)
        return 2
    def _copy_with_retry(src: Path, dest: Path, attempts: int = 5) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(attempts):
            try:
                shutil.copy2(src, dest)
                return dest
            except PermissionError:
                if attempt == attempts - 1:
                    alt = dest.with_name(dest.stem + "_new" + dest.suffix)
                    shutil.copy2(src, alt)
                    print(f"WARN: {dest.name} locked — wrote {alt.name}", file=sys.stderr)
                    return alt
                time.sleep(2)
        return dest

    out_written = _copy_with_retry(docx, OUT_DOCX)
    phase_written = _copy_with_retry(docx, PHASE_OUT)
    local = ROOT / "csr_tool" / "Deucrictibant_openrouter_e2e.docx"
    for dest in (local, ROOT / "csr_tool" / "Deucrictibant_reference_build.docx"):
        for attempt in range(5):
            try:
                shutil.copy2(docx, dest)
                break
            except PermissionError:
                if attempt == 4:
                    alt = dest.with_name(dest.stem + "_new" + dest.suffix)
                    shutil.copy2(docx, alt)
                    print(f"WARN: {dest.name} locked — wrote {alt.name}", file=sys.stderr)
                else:
                    time.sleep(2)
    placed = res.get("placed") or []
    key = [p for p in placed if re.search(r"early|11\.5\.1|14 Tables|9\.3\.1", str(p), re.I)]
    metrics = _audit_docx(out_written)
    report = {
        "seconds": round(time.time() - t0, 1),
        "placed_count": len(placed),
        "placed_key": key[:25],
        "missing": res.get("missing") or [],
        "metrics": metrics,
    }
    (ROOT / "csr_tool" / "_reference_build_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8",
    )
    _export_timer.mark("copy_audit")
    cbt.write_report(_export_timer, ROOT / "csr_tool" / "_last_export_timing.json")
    for line in _export_timer.summary_lines():
        print(f"  {line}", flush=True)
    print(f"Done in {report['seconds']:.0f}s → {out_written} ({metrics['bytes']:,} bytes)", flush=True)
    if phase_written != PHASE_OUT:
        print(f"  phase copy → {phase_written}", flush=True)
    print(f"  w:tbl={metrics['w_tbl']} TableS={metrics['table_s']} chars={metrics['chars']}", flush=True)
    for line in key[:12]:
        print(f"  + {line}", flush=True)
    ok_tlf = metrics["w_tbl"] > 15 or metrics["table_s"] > 5
    if not ok_tlf:
        print("WARN: TLF table density still low", file=sys.stderr)
    return 0 if (ok_tlf or any("early" in str(p).lower() for p in placed)) else 2


if __name__ == "__main__":
    raise SystemExit(main())