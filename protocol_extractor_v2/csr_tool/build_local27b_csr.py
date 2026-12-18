"""Full Deucrictibant CSR on local Ollama gemma3:27b (Step 1 + Word) with timing reports."""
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
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv

load_dotenv(ROOT.parent / ".env")
load_dotenv(ROOT / ".env")

# Process env wins — local gemma3:27b only (no OpenRouter / Ollama Cloud).
os.environ.pop("OLLAMA_API_KEY", None)
os.environ["CSR_LLM_PROVIDER"] = "ollama"
os.environ["CSR_LLM_ROUTING"] = "local"
os.environ["LLM_PROVIDER"] = "ollama"
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:11434"
for _k in ("OLLAMA_MODEL", "OLLAMA_CHAT_MODEL", "OLLAMA_VISION_MODEL", "CSR_TEXT_MODEL"):
    os.environ[_k] = "gemma3:27b"
os.environ.setdefault("OLLAMA_KEEP_ALIVE", "-1")
os.environ.setdefault("PIP_VISION_CONCURRENCY", "1")
os.environ.setdefault("CSR_HIGH_PARALLEL", "0")
os.environ.setdefault("CSR_TABLE_WORKERS", "1")
os.environ.setdefault("CSR_FIGURE_WORKERS", "1")
os.environ.setdefault("CSR_BUNDLE_WORKERS", "1")
os.environ.setdefault("CSR_LLM_CONCURRENCY", "1")
os.environ["CSR_CLAUDE_REVIEW"] = "0"
os.environ.setdefault("CSR_EARLY_TLF_PLACEMENT", "1")
os.environ.setdefault("CSR_EXPLAIN_FIGURES", "1")
os.environ.setdefault("CSR_JSON_CACHE", "1")
os.environ.pop("CSR_FAST_BUILD", None)

if os.environ.get("CSR_ISOLATED_PIP_DB", "0").strip().lower() in ("1", "true", "yes", "on"):
    _dbdir = ROOT / "var" / "cli_build_dbs"
    _dbdir.mkdir(parents=True, exist_ok=True)
    os.environ["DATABASE_URL"] = (
        f"sqlite:///{(_dbdir / f'pip_build_{os.getpid()}_{int(time.time())}.db').as_posix()}"
    )

import pip_bridge  # noqa: E402 — apply routing before extract

OUT_DOCX = Path(
    os.environ.get(
        "CSR_OUTPUT_DOCX",
        str(Path.home() / "Downloads" / "Deucrictibant_CSR_gemma3_27b_local.docx"),
    )
)
REPORT = ROOT / "csr_tool" / "_local27b_build_report.json"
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
from csr_exc import swallow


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
    }


def main() -> int:
    import csr_build_timing as cbt
    import csr_speed as cs

    cs.ensure_full_quality_steps()
    _mode = cs.apply_build_env()
    print(f"Model: gemma3:27b  route: {os.environ.get('CSR_LLM_ROUTE_STATUS')}  mode: {_mode}", flush=True)
    print(f"Protocol: {PROTO.is_file()}  TLF: {TLF.is_file()}", flush=True)
    if not PROTO.is_file():
        print("Missing protocol PDF", file=sys.stderr)
        return 2

    started = datetime.now(timezone.utc).isoformat()
    (ROOT / "csr_tool" / "_local27b_build_start.txt").write_text(started, encoding="utf-8")

    t0 = time.time()

    def _progress(stage, msg):
        label = f"{stage:.0%}" if isinstance(stage, (int, float)) else str(stage)
        print(f"  {label} {msg}", flush=True)

    _export_timer = cbt.BuildTimer("CSR Word export (gemma3:27b local)")
    print("Step 1: extract_package (tables, figures, summaries)…", flush=True)
    pkg, page, items, figs, synopsis, objectives, soa, dropped = extract_package(
        PROTO, tlf_path=TLF if TLF.is_file() else None, progress=_progress,
    )
    print(f"Tables: {len(items)}  figures: {len(figs)}  dropped: {len(dropped)}", flush=True)
    _export_timer.mark("extract_package_done", tables=len(items), figures=len(figs))

    proto_res = pkg[0]["result"]
    tlf_res = pkg[1]["result"] if len(pkg) > 1 else None
    if objectives is None or not (getattr(objectives, "markdown", "") or "").strip():
        try:
            objectives = CA.objectives_content(proto_res)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_tool/build_local27b_csr")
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
        section_bundles = cs.run_bundle_tasks([
            ("9", lambda: er.build_section9_bundles(items, figs, study_ctx=study_ctx)),
            ("12", lambda: er.build_section12_bundles(items, figs, study_ctx=study_ctx)),
            ("11.5", lambda: {"11.5": er.build_section_11_5_bundle(items, figs, study_ctx=study_ctx)}),
        ])
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/build_local27b_csr")
    sec981 = ""
    try:
        sec981 = csr_builder.extract_sec981_protocol_text(proto_res, title_page=page) or ""
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/build_local27b_csr")
    rep = (pkg[0].get("protocol_version_report") or {}) if pkg else {}
    if not sec981.strip():
        try:
            sec981 = spg.amendment_statement(rep) or ""
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_tool/build_local27b_csr")

    print("Word: fill_template…", flush=True)
    outdir = tempfile.mkdtemp(prefix="local27b_csr_")
    res = ce.fill_template(
        ce.DEFAULT_TEMPLATE, page, items, "Deucrictibant_gemma3_27b", outdir,
        synopsis=synopsis, objectives=objectives, soa=soa, sec981=sec981 or None,
        sec5_subs=sec5_subs, personnel=personnel, abbr_rows=abbr_rows, centres=centres,
        figures=figs, section_bundles=section_bundles, package_docs=pkg, export_pdf=False,
    )
    _export_timer.mark("fill_template", placed=len(res.get("placed") or []))
    docx = Path(res.get("docx") or "")
    if not docx.is_file():
        print("Export failed — no DOCX", file=sys.stderr)
        return 2

    OUT_DOCX.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(docx, OUT_DOCX)
    _export_timer.mark("copy_docx")
    cbt.merge_content_and_export_timing(_export_timer)

    wall_s = round(time.time() - t0, 1)
    metrics = _audit_docx(OUT_DOCX)
    report = {
        "model": "gemma3:27b",
        "routing": "local",
        "started_utc": started,
        "wall_total_s": wall_s,
        "tables": len(items),
        "figures": len(figs),
        "docx": str(OUT_DOCX),
        "metrics": metrics,
        "export_timing": _export_timer.to_dict(),
    }
    REPORT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for line in _export_timer.summary_lines():
        print(f"  {line}", flush=True)
    print(f"Done in {wall_s:.0f}s → {OUT_DOCX}", flush=True)
    print(f"  Timings: csr_tool/_last_build_timing.json (Step 1), _last_export_timing.json (export)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())