"""Assemble CSR export inputs the same way CSR Composer's content build does (CLI/E2E)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import csr_assembly as CA
import csr_builder
import csr_figures as CF
import csr_synopsis
from csr_exc import swallow


def extract_package(
    proto_path: Path,
    *,
    tlf_path: Path | None = None,
    progress=None,
) -> tuple[list[dict], Any, list, list, Any, Any, str]:
    """Return (package_docs, page, items, figures, synopsis, objectives, soa markdown source)."""
    from pip_bridge import extract_pdf
    import csr_build_timing as cbt
    import csr_speed as cs
    import study_package_gate as spg

    _timer = cbt.BuildTimer("CLI extract_package")
    cs.apply_build_env()
    _timer.mark("env")

    raw = proto_path.read_bytes()
    cleaned, amend_rep = spg.strip_superseded_protocol_versions(raw)
    proto_res = extract_pdf(cleaned, proto_path.name, progress)
    _timer.mark("protocol_extract")
    try:
        proto_res.pdf_bytes = cleaned
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/csr_build_package")
    pkg: list[dict] = [{
        "kind": "protocol",
        "result": proto_res,
        "name": proto_path.name,
        "protocol_version_report": amend_rep,
    }]
    tlf_res = None
    if tlf_path and tlf_path.is_file():
        tlf_res = extract_pdf(tlf_path.read_bytes(), tlf_path.name, progress)
        _timer.mark("tlf_extract")
        pkg.append({"kind": "tlf", "result": tlf_res, "name": tlf_path.name})

    use_llm = __import__("os").environ.get("CSR_USE_LLM", "0").strip().lower() in (
        "1", "true", "yes", "on",
    )
    page = csr_builder.build_csr_title_page(proto_res, use_llm=use_llm)
    synopsis = csr_synopsis.build_csr_synopsis(
        proto_res, title_page=page, sap_result=tlf_res, use_llm=use_llm)
    synopsis = csr_synopsis.apply_synopsis_overrides(
        synopsis, csr_synopsis.load_synopsis_overrides())
    objectives = CA.objectives_content(proto_res)
    soa = CA.schedule_of_assessments(proto_res)
    if soa is not None:
        CA.merge_soa_invest_plan_footnotes(soa, proto_res)

    sources: list[tuple[str, object]] = [("protocol", proto_res)]
    if tlf_res is not None:
        sources.append(("tlf", tlf_res))
    items, dropped = CA.collect_tlf_items(sources, progress=progress)
    _timer.mark("collect_tlf")
    if tlf_res is not None and items:
        items = CA.enrich_table_captions_and_footnotes(items, tlf_res)

    glossary = ""
    try:
        glossary = CA.abbreviation_glossary([proto_res] + ([tlf_res] if tlf_res else []))
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/csr_build_package")
    if cs.is_fast_build():
        for it in items:
            it.summary = cs.table_summary_fallback(it)
    else:

        def _summ(it):
            return CA.summarize_table(
                it.name,
                it.markdown,
                glossary=glossary,
                footnote=getattr(it, "footnote", "") or "",
                formal_caption=getattr(it, "formal_caption", "") or "",
            )

        cs.parallel_table_summaries(items, _summ, progress=progress, n_total=len(items) or 1)
    _timer.mark("table_summaries")

    figs = CF.collect_figures(
        protocol_result=proto_res,
        tlf_results=[tlf_res] if tlf_res is not None else None,
        study_ctx=getattr(page, "study_context", None),
    )
    _explain = __import__("os").environ.get("CSR_EXPLAIN_FIGURES", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )
    if _explain and figs:
        try:
            _fw = int(__import__("os").environ.get("CSR_FIGURE_WORKERS", "8"))
        except ValueError:
            _fw = 8
        CF.explain_figures(figs, "14", max_workers=max(1, min(_fw, len(figs))))
    _timer.mark("package_ready", tables=len(items), figures=len(figs))
    try:
        cbt.write_report(_timer)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/csr_build_package")

    return pkg, page, items, figs, synopsis, objectives, soa, dropped