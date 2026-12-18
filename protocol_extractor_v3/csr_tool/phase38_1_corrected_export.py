"""Build RAPIDE3_CORRECTED_CSR.docx/pdf into repo phase38_1/ (Phase 38.1 deliverable)."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
OUT_DIR = REPO / "phase38_1"
OUT_DOCX = OUT_DIR / "RAPIDE3_CORRECTED_CSR.docx"
OUT_PDF = OUT_DIR / "RAPIDE3_CORRECTED_CSR.pdf"
TEMPLATE = Path(r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_03.12.2026.doc")
PROTO = Path(
    os.environ.get(
        "PHASE38_COMPOSITE",
        r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, Placebo-controlled, "
        r"Cross-over Study of Oral Deucrictibant.pdf",
    )
)

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
os.environ.setdefault("CSR_SYNOPSIS_VERBATIM_TABLE", "1")
os.environ.setdefault("CSR_TITLE_PAGE_LLM", "0")
os.environ.setdefault("CSR_SYNOPSIS_TABLE2_LLM", "0")
os.environ.setdefault("CSR_SYNOPSIS_TABLE2_MODE", "template")
os.environ.setdefault("CSR_SYNOPSIS_TABLE1_BACKFILL", "0")
os.environ.setdefault("CSR_SOA_DUPLICATE_SECTIONS", "1")
os.environ.setdefault("CSR_FIGURE_DPI", "256")
os.environ.setdefault("CSR_RENUMBER_FIGURES", "1")
os.environ.setdefault("CSR_SIDEHEAD_LETTER_SECTIONS", "")
os.environ.setdefault("CSR_SIDEHEAD_DECIMAL_SECTIONS", "7,9")
os.environ.setdefault("CSR_SIDEHEAD_DECIMAL_ONLY_PREFIXES", "9.5")
os.environ.setdefault("CSR_SUMMARY_MIN_TIER", "good")
os.environ.setdefault("CSR_STRIP_SIDEHEADING_MARKERS", "7,9")
os.environ.setdefault("CSR_SEC9_MATCH_13NOV", "1")
os.environ.setdefault("CSR_SEC6_PERSONNEL_LLM", "0")
os.environ.setdefault("CSR_EXPORT_PDF", "1")
os.environ.pop("CSR_FAST_BUILD", None)

import csr_assembly as CA
import csr_builder
import csr_export as ce
import csr_figures as CF
import csr_sections_56 as s56
import csr_synopsis
import pip_bridge
import study_package_gate as spg
from csr_exc import swallow


def _profile(msg: str, t0: float) -> float:
    if os.environ.get("CSR_PIPELINE_PROFILE", "1").strip().lower() not in (
        "0", "false", "no", "off",
    ):
        print(f"[pipeline +{time.time() - t0:.1f}s] {msg}", flush=True)
    return time.time()


def main() -> int:
    if not PROTO.is_file():
        print(f"Missing composite: {PROTO}", file=sys.stderr)
        return 2
    if not TEMPLATE.is_file():
        print(f"Missing template: {TEMPLATE}", file=sys.stderr)
        return 2
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    t_step = t0
    raw = PROTO.read_bytes()
    proto_result = pip_bridge.extract_pdf(raw, PROTO.name, force=False)
    t_step = _profile("extract_pdf", t_step)
    sap_result = proto_result if spg._embeds_sap(proto_result) else None
    tlf_views = []
    tv = spg.embedded_tlf_view(proto_result, getattr(proto_result, "document_id", "DOC"))
    if tv is not None:
        tlf_views.append(tv)
    pkg_docs = [{"kind": "protocol", "name": PROTO.name, "result": proto_result}]
    if sap_result is not None:
        pkg_docs.append({"kind": "sap", "name": PROTO.name, "result": sap_result})
    if tlf_views:
        pkg_docs.append({"kind": "tlf", "name": "embedded_tlf.pdf", "result": tlf_views[0]})

    page = csr_builder.build_csr_title_page(proto_result, use_llm=True, use_llm_title=False)
    synopsis = csr_synopsis.build_csr_synopsis(
        proto_result, title_page=page, sap_result=sap_result, use_llm=False)
    objectives = CA.objectives_content(proto_result)
    soa = CA.schedule_of_assessments(proto_result)
    CA.merge_soa_invest_plan_footnotes(soa, proto_result)
    sec5_subs = s56.extract_section5_subs(proto_result, page, use_llm=True)
    personnel = s56.merge_section6_personnel(page, proto_result, use_llm=False)
    sources: list[tuple[str, object]] = [("protocol", proto_result)]
    for tv_item in tlf_views:
        sources.append(("tlf", tv_item))
    tlf_items, tlf_dropped = CA.collect_tlf_items(sources)
    tlf_enrich_src = tlf_views[0] if tlf_views else proto_result
    tlf_items = CA.enrich_table_captions_and_footnotes(list(tlf_items), tlf_enrich_src)
    # Second-pass recovery for S-tables still missing a grid after layout extraction.
    miss_s = CA.missing_supplementary_table_labels(tlf_enrich_src, tlf_items)
    if miss_s:
        tlf_items.extend(CA.extract_sn_tables(tlf_enrich_src, labels=miss_s))
        tlf_items = CA.enrich_table_captions_and_footnotes(tlf_items, tlf_enrich_src)
        tlf_items, _ = CA.dedupe_tlf_items(tlf_items)
    if os.environ.get("CSR_VISION_RECOVER_TABLES", "1").strip().lower() not in (
        "0", "false", "no", "off",
    ):
        tlf_items, vision_stats = CA.repair_incomplete_tlf_extractions(proto_result, tlf_items)
        tlf_items, _ = CA.dedupe_tlf_items(tlf_items)
        import pip_bridge as _pb

        _vm = os.environ.get("CSR_VISION_REPAIR_MODEL") or os.environ.get("NVIDIA_MODEL", "")
        print(
            f"vision_repair provider={os.environ.get('CSR_VISION_REPAIR_PROVIDER', 'nvidia')} "
            f"model={_vm or 'default'} dedicated={_pb.use_dedicated_repair_vision()} "
            f"dropped_soa={len(vision_stats.get('dropped_soa', []))} "
            f"ok={len(vision_stats.get('vision_ok', []))} failed={len(vision_stats.get('vision_failed', []))}"
        )
    t_step = _profile(f"vision_repair ({len(tlf_items)} tables)", t_step)
    print(f"tlf_items={len(tlf_items)} dropped={len(tlf_dropped)} missing_S_recovered={len(miss_s or [])}")
    abbr_rows = CA.abbreviations_table([x for x in [proto_result, sap_result] + tlf_views if x is not None])
    glossary = ""
    try:
        glossary = CA.abbreviation_glossary([proto_result, sap_result] + tlf_views)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/phase38_1_corrected_export")
    if soa is not None:
        try:
            soa.summary = CA.populate_soa_summary(
                soa, glossary=glossary, protocol_result=proto_result)
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_tool/phase38_1_corrected_export")
    import csr_speed as cs

    cs.apply_build_env()
    if cs.is_fast_build():
        for it in tlf_items:
            it.summary = cs.table_summary_fallback(it)
    elif tlf_items:

        def _summ(it):
            return CA.ensure_table_summary_quality(
                it.name,
                it.markdown,
                glossary=glossary,
                footnote=getattr(it, "footnote", "") or "",
                formal_caption=getattr(it, "formal_caption", "") or "",
                existing=(getattr(it, "summary", "") or "").strip(),
                min_tier=os.environ.get("CSR_SUMMARY_MIN_TIER", "good"),
            )

        cs.parallel_table_summaries(tlf_items, _summ, n_total=len(tlf_items))
    t_step = _profile(f"table_summaries ({len(tlf_items)} items)", t_step)

    figures = CF.collect_figures(
        protocol_result=proto_result,
        tlf_results=tlf_views or None,
        sap_result=sap_result,
        study_ctx=getattr(page, "study_context", None),
    )
    CF.attach_protocol_context_for_figures(
        figures,
        proto_result,
        study_design=getattr(page.study_design, "value", "") if getattr(page, "study_design", None) else "",
        objectives_md=getattr(objectives, "markdown", "") if objectives else "",
    )
    print(f"figures captured: {len(figures)} (CSR_FIGURE_DPI={os.environ.get('CSR_FIGURE_DPI', '200')})")
    _explain = os.environ.get("CSR_EXPLAIN_FIGURES", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )
    if _explain and figures:
        try:
            _fw = int(os.environ.get("CSR_FIGURE_WORKERS", "6"))
        except ValueError:
            _fw = 6
        CF.explain_figures(figures, "14", max_workers=max(1, min(_fw, len(figures))))
        CF.explain_figures_missing(figures, "14", max_workers=max(1, min(_fw, len(figures))))
    t_step = _profile(f"figure_explain ({len(figures or [])} figs)", t_step)

    work = tempfile.mkdtemp(prefix="phase38_csr_")
    tpl = Path(work) / "_tpl.doc"
    shutil.copy2(TEMPLATE, tpl)
    _export_pdf = os.environ.get("CSR_EXPORT_PDF", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )
    res = ce.fill_template(
        str(tpl),
        page,
        tlf_items,
        "RAPIDE3_CORRECTED_CSR",
        work,
        synopsis=synopsis,
        objectives=objectives,
        soa=soa,
        sec5_subs=sec5_subs,
        personnel=personnel,
        abbr_rows=abbr_rows,
        figures=figures,
        package_docs=pkg_docs,
        export_pdf=_export_pdf,
    )
    t_step = _profile("fill_template (+ optional PDF)", t_step)
    docx = Path(res.get("docx") or "")
    pdf = Path(res.get("pdf") or "")
    if not docx.is_file():
        print("fill_template failed:", res, file=sys.stderr)
        return 3
    shutil.copy2(docx, OUT_DOCX)
    if pdf.is_file():
        shutil.copy2(pdf, OUT_PDF)
    elif OUT_DOCX.is_file():
        p = ce.export_pdf_from_docx(str(OUT_DOCX), str(OUT_PDF))
        if not p:
            print("PDF export failed", file=sys.stderr)
    print(f"OK in {time.time()-t0:.1f}s")
    print("docx:", OUT_DOCX)
    print("pdf:", OUT_PDF if OUT_PDF.is_file() else "(missing)")
    try:
        import subprocess

        vrf = ROOT / "csr_tool" / "phase38_1_verify_synopsis_docx.py"
        if vrf.is_file() and OUT_DOCX.is_file():
            subprocess.run([sys.executable, str(vrf), str(OUT_DOCX)], check=False)
        subprocess.run([sys.executable, str(ROOT / "csr_tool" / "phase38_1_build.py")], check=False)
    except Exception as _ex:
        print("post-build audit:", _ex)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())