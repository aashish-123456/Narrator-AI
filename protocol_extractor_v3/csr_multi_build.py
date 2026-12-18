"""Execute version-aligned multi-CSR builds (protocol + SAP + TLF pairing)."""
from __future__ import annotations

import re
import types
from csr_exc import swallow


def _ns(pdf_bytes, filename: str, doc_id: str):
    return types.SimpleNamespace(
        pdf_bytes=pdf_bytes,
        filename=filename,
        document_id=doc_id,
        pages=[],
    )


def tlf_items_from_bytes(tlf_bytes, doc_id: str = "TLF"):
    if not tlf_bytes:
        return []
    import csr_assembly
    res = _ns(tlf_bytes, "TLF.pdf", doc_id)
    items = csr_assembly.tlf_items(res) or []
    if not items:
        items = csr_assembly.extract_sn_tables(res) or []
    items, _ = csr_assembly.dedupe_tlf_items(items)
    return items


def sap_951_from_bytes(sap_bytes, doc_id: str = "SAP"):
    if not sap_bytes:
        return []
    import csr_assembly
    res = _ns(sap_bytes, "SAP.pdf", doc_id)
    return csr_assembly.sap_analysis_items(res) or []


def build_one_csr_from_plan(
    plan: dict,
    *,
    slug: str,
    outdir: str,
    template,
    export_kwargs: dict,
):
    """Run fill_template for one plan row; returns export result dict + metadata."""
    import csr_builder
    import csr_synopsis
    import csr_assembly
    import csr_sections_56
    import csr_export
    import study_package_gate as spg

    label = plan.get("label") or "Protocol"
    safe = re.sub(r"[^\w\-]+", "_", label).strip("_")[:40]
    proto_bytes = plan.get("protocol_bytes") or b""
    sap_bytes = plan.get("sap_bytes")
    tlf_bytes = plan.get("tlf_bytes")

    v_res = _ns(proto_bytes, f"Protocol_{safe}.pdf", f"PROTO_{safe.upper()}")
    v_sap = _ns(sap_bytes, "SAP.pdf", f"SAP_{safe.upper()}") if sap_bytes else None

    v_page = csr_builder.build_csr_title_page(v_res, use_llm=False)
    v_syn = csr_synopsis.build_csr_synopsis(v_res, title_page=v_page, sap_result=v_sap, use_llm=False)
    v_obj = csr_assembly.objectives_content(v_res)
    v_soa = csr_assembly.schedule_of_assessments(v_res)
    if v_soa is not None:
        csr_assembly.merge_soa_invest_plan_footnotes(v_soa, v_res)
    v_sec5 = csr_sections_56.extract_section5_subs_with_title_page(v_res, v_page)
    try:
        import csr_section_integrity as si5
        v_sec5 = si5.repair_sec5_subs(v_sec5)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_multi_build")
    v_pers = csr_sections_56.extract_section6_personnel(v_page, v_res)
    try:
        pp = csr_sections_56.extract_section6_personnel_from_protocol(v_res)
        if not pp:
            pp = csr_sections_56.extract_section6_personnel_regex(v_res)
        for k, v in (pp or {}).items():
            if v and len(v) > len(v_pers.get(k, "")):
                v_pers[k] = v
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_multi_build")

    v_tlf_items = tlf_items_from_bytes(tlf_bytes, f"TLF_{safe.upper()}")
    v_sap_951 = sap_951_from_bytes(sap_bytes, f"SAP_{safe.upper()}") if sap_bytes else []

    others = export_kwargs.get("_other_labels") or []
    latest = export_kwargs.get("_latest_label") or label
    v_rep = spg.amendment_statement({
        "kept": label,
        "removed": [{"version": x} for x in others],
        "latest": latest,
    })

    v_slug = f"{slug}_{safe}"
    pkg = [
        {"kind": "protocol", "result": v_res, "name": v_res.filename},
        {"kind": "sap", "result": v_sap, "name": "SAP.pdf"} if v_sap else None,
        {"kind": "tlf", "result": _ns(tlf_bytes, "TLF.pdf", f"TLF_{safe}"), "name": "TLF.pdf"}
        if tlf_bytes else None,
    ]
    pkg = [d for d in pkg if d and d.get("result") is not None]

    ek = export_kwargs
    res = csr_export.fill_template(
        template, v_page, v_tlf_items, f"{v_slug}_CSR", outdir,
        sap_951=v_sap_951,
        sap_doc=v_sap,
        sap_url=ek.get("sap_url", ""),
        abbr_rows=ek.get("abbr_rows"),
        synopsis=v_syn,
        sec5="",
        sec6="",
        objectives=v_obj,
        soa=v_soa,
        sec912=ek.get("sec912"),
        sec981=v_rep or ek.get("sec981", ""),
        centres=ek.get("centres"),
        sec945=ek.get("sec945"),
        sec5_subs=v_sec5,
        sec6_subs=[],
        personnel=v_pers,
        signatures=ek.get("signatures"),
        composition=ek.get("composition"),
        figures=ek.get("figures"),
        section95_model=ek.get("section95_model"),
        section_bundles=ek.get("section_bundles"),
        rag_narratives=ek.get("rag_narratives"),
        package_docs=pkg or ek.get("package_docs"),
        package_confirmations=ek.get("package_confirmations"),
        manual_fill=ek.get("manual_fill"),
    )
    return {
        "label": label,
        "slug": v_slug,
        "pairing_notes": plan.get("pairing_notes", ""),
        "export": res,
        "tlf_count": len(v_tlf_items),
        "sap_sections": len(v_sap_951),
    }
