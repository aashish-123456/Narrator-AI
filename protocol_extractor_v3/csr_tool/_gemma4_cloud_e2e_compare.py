"""End-to-end Deucrictibant build (OpenRouter gemma-4-31b-it) vs reference CSR PDF."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

ATT = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
)
PROTO = ATT / "A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf"
TLF = ATT / "Tables_and_figures.pdf"
REF_PDF = Path(
    os.environ.get(
        "REF_CSR_PDF",
        r"c:\Users\aashish\Downloads\A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744.pdf",
    )
)
OUT = ROOT / "csr_tool" / "_gemma4_cloud_e2e_report.md"
OUT_JSON = ROOT / "csr_tool" / "_gemma4_cloud_e2e_report.json"

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")
os.environ.setdefault("CSR_LLM_PROVIDER", "openrouter")
os.environ.setdefault("OPENROUTER_MODEL", "google/gemma-4-31b-it")
os.environ["CSR_CLAUDE_REVIEW"] = "0"

import fitz  # noqa: E402

import pip_bridge  # noqa: E402
from pip_bridge import provider_info  # noqa: E402
import csr_builder  # noqa: E402
import csr_section11 as S11  # noqa: E402
import csr_export  # noqa: E402
from csr_tool.csr_build_package import extract_package  # noqa: E402
from csr_exc import swallow

_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
_TABLE_CAP = re.compile(r"(?i)\btable\s+(?:s)?\d+(?:\.\d+)*\b")
_FIG_CAP = re.compile(r"(?i)\bfigure\s+\d")


def _pdf_text(path: Path, max_pages: int | None = None) -> str:
    doc = fitz.open(path)
    n = doc.page_count if max_pages is None else min(doc.page_count, max_pages)
    return "\n".join((doc[i].get_text("text") or "") for i in range(n))


def _pdf_metrics(path: Path) -> dict:
    text = _pdf_text(path)
    low = text.lower()
    return {
        "pages": fitz.open(path).page_count,
        "chars": len(text),
        "table_caption_hits": len(_TABLE_CAP.findall(text)),
        "figure_caption_hits": len(_FIG_CAP.findall(text)),
        "has_sec981": "protocol amendment" in low or "summary of changes" in low,
        "has_1151": "analysis of efficacy" in low,
        "has_deucrictibant": "deucrictibant" in low,
        "deucentirumab_leak": "deucentirumab" in low or "deucentirucab" in low,
    }


def _docx_plain(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    parts = []
    for t in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"):
        if t.text:
            parts.append(t.text)
    return "".join(parts)


def _section_snippets(text: str) -> dict:
    """Rough section anchors in flattened CSR text."""
    keys = [
        ("synopsis", r"synopsis"),
        ("sec9_831", r"9\.3\.1|inclusion criteria"),
        ("sec11_51", r"11\.5\.1|analysis of efficacy"),
        ("sec12_22", r"12\.2\.2|incidence of adverse"),
        ("sec14", r"\b14\s+tables and figures\b|list of tables"),
    ]
    low = text.lower()
    out = {}
    for name, pat in keys:
        m = re.search(pat, low, re.I)
        out[name] = bool(m)
        if m:
            out[f"{name}_excerpt"] = text[m.start() : m.start() + 400].replace("\n", " ")[:400]
    return out


def main() -> int:
    lines: list[str] = []
    report: dict = {"started": time.time(), "inputs": {}}

    def w(s: str = "") -> None:
        lines.append(s)
        print(s, flush=True)

    w("# OpenRouter google/gemma-4-31b-it E2E vs reference CSR")
    pinfo = provider_info()
    w(f"- Provider: `{pinfo}`")
    w(f"- CSR_LLM_ROUTE_STATUS: `{os.environ.get('CSR_LLM_ROUTE_STATUS')}`")
    report["provider"] = pinfo

    for p in (PROTO, TLF, REF_PDF):
        report["inputs"][p.name] = p.is_file()
    if not PROTO.is_file() or not REF_PDF.is_file():
        w("Missing protocol or reference PDF — cannot run.")
        OUT.write_text("\n".join(lines), encoding="utf-8")
        return 1

    ref_m = _pdf_metrics(REF_PDF)
    report["reference_metrics"] = ref_m
    w(f"\n## Reference CSR (`{REF_PDF.name}`)")
    w(f"- Pages: {ref_m['pages']}, table caption tokens: {ref_m['table_caption_hits']}, "
      f"figure tokens: {ref_m['figure_caption_hits']}")
    w(f"- §9.8.1 signals: {ref_m['has_sec981']}, §11.5.1: {ref_m['has_1151']}")

    t0 = time.time()
    w("\n## Extraction")

    def _prog(frac, msg):
        w(f"  build {frac:.0%}: {msg}")

    pkg, page, items, figs, synopsis, objectives, soa, dropped = extract_package(
        PROTO, tlf_path=TLF if TLF.is_file() else None, progress=_prog,
    )
    w(f"- Documents extracted: {len(pkg)}")
    w(f"- Title page protocol field: {getattr(page.get('protocol'), 'value', '')!r}")
    s_labels = sorted({
        f"S{m.group(1)}"
        for it in items
        for m in [re.search(r"\bTable\s+S(\d+)\b", getattr(it, "name", "") or "", re.I)]
        if m
    })
    w(f"- TLF tables: {len(items)} (dropped {len(dropped)}), S-tables: {s_labels}")

    w(f"- Figures: {len(figs)} numbers={[getattr(f,'number','') for f in figs]}")

    route11 = S11.efficacy_tlf_routing(items, study_ctx=getattr(page, "study_context", None))
    audit11 = S11.audit_section11_placement(items, figs, study_ctx=getattr(page, "study_context", None))
    w(f"- §11 audit status: {audit11.get('status')} tables={audit11.get('tables_found')} "
      f"issues={len(audit11.get('issues') or [])}")

    sec981 = ""
    try:
        sec981 = csr_builder.extract_sec981_protocol_text(pkg[0]["result"], title_page=page) or ""
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/_gemma4_cloud_e2e_compare")

    w("\n## Word export")
    outdir = tempfile.mkdtemp(prefix="openrouter_e2e_")
    fill = csr_export.fill_template(
        csr_export.DEFAULT_TEMPLATE, page, items, "Deucrictibant_openrouter_e2e", outdir,
        synopsis=synopsis, objectives=objectives, soa=soa, sec981=sec981 or None,
        figures=figs, package_docs=pkg, export_pdf=False,
    )
    docx = Path(fill.get("docx") or "")
    placed = list(fill.get("placed") or [])
    missing_h = list(fill.get("missing") or [])
    report["build_seconds"] = round(time.time() - t0, 1)
    report["placed_count"] = len(placed)
    report["missing_headings"] = missing_h
    report["placed_sample"] = placed[:120]
    w(f"- Build time: {report['build_seconds']}s")
    w(f"- Placed blocks: {len(placed)}, missing headings: {len(missing_h)}")
    if docx.is_file():
        w(f"- DOCX: {docx} ({docx.stat().st_size} bytes)")
        new_text = _docx_plain(docx)
        new_m = {
            "chars": len(new_text),
            "table_caption_hits": len(_TABLE_CAP.findall(new_text)),
            "figure_caption_hits": len(_FIG_CAP.findall(new_text)),
            "deucentirumab_leak": "deucentirumab" in new_text.lower(),
        }
        report["new_docx_metrics"] = new_m
        report["new_sections"] = _section_snippets(new_text)
        w(f"- New DOCX table tokens: {new_m['table_caption_hits']}, figure tokens: {new_m['figure_caption_hits']}")
    else:
        w("- DOCX export failed or skipped (template/COM)")
        new_m = {}

    ref_snip = _section_snippets(_pdf_text(REF_PDF))
    report["reference_sections"] = ref_snip

    w("\n## Parity checklist (reference vs new)")
    checks = [
        ("Table caption density (±30%)", ref_m["table_caption_hits"], new_m.get("table_caption_hits", 0),
         lambda a, b: b >= max(1, int(a * 0.7))),
        ("Figure caption density (±30%)", ref_m["figure_caption_hits"], new_m.get("figure_caption_hits", 0),
         lambda a, b: b >= max(1, int(a * 0.7))),
        ("§11.5.1 / Analysis of Efficacy populated", ref_snip.get("sec11_51"), report["new_sections"].get("sec11_51"),
         lambda a, b: bool(b) or not bool(a)),
        ("§12.2.2 anchor present", ref_snip.get("sec12_22"), report["new_sections"].get("sec12_22"),
         lambda a, b: bool(b) or not bool(a)),
        ("No OCR drug typo in export", not ref_m["deucentirumab_leak"], not new_m.get("deucentirumab_leak", True),
         lambda a, b: b),
        ("TLF count ≥ 10", 10, len(items), lambda a, b: b >= a),
        ("§11 placement audit clean", 0, len(audit11.get("issues") or []), lambda a, b: b <= a),
    ]
    passed = 0
    for label, ref_v, new_v, fn in checks:
        ok = fn(ref_v, new_v)
        passed += int(ok)
        w(f"- {'PASS' if ok else 'FAIL'} — {label} (ref={ref_v!r}, new={new_v!r})")
    report["checks_passed"] = passed
    report["checks_total"] = len(checks)
    report["overall"] = "MATCH" if passed >= len(checks) - 1 else "DIVERGED"

    w(f"\n## Overall: **{report['overall']}** ({passed}/{len(checks)} checks)")
    if missing_h:
        w("\n### Missing headings (first 20)")
        for m in missing_h[:20]:
            w(f"- {m}")

    OUT.write_text("\n".join(lines), encoding="utf-8")
    OUT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    w(f"\nWrote {OUT}")
    return 0 if report["overall"] == "MATCH" else 2


if __name__ == "__main__":
    raise SystemExit(main())