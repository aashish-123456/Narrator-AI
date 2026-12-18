"""Section-by-section population inventory for a document package (no Word export).

Uses Ollama only (never OpenAI) when --llm is on (default).

Usage:
  python scripts/section_population_inventory.py --package oncology
  python scripts/section_population_inventory.py --package copd_mixed --model gpt-oss:20b
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from csr_exc import swallow

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PACKAGES = {
    "oncology": {
        "label": "Oncology (protocol+embedded SAP + tables)",
        "protocol": Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology Study protocol..pdf"),
        "sap": None,
        "tlf": Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf"),
    },
    "copd_mixed": {
        "label": "COPD protocol + foreign SAP + foreign TLF",
        "protocol": Path(r"C:\Users\aashish\Downloads\Protocols\COPD.pdf"),
        "sap": Path(r"C:\Users\aashish\Downloads\SAP_002(Common Warts).pdf"),
        "tlf": Path(r"C:\Users\aashish\Downloads\Tables and figures.pdf"),
    },
}


def configure_ollama(model: str) -> str:
    """Force LLM gateway to Ollama before any pip_bridge / gateway import."""
    os.environ["LLM_PROVIDER"] = "ollama"
    os.environ["OLLAMA_MODEL"] = model
    os.environ.setdefault("OLLAMA_BASE_URL", "https://ollama.com")
    for drop in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        os.environ.pop(drop, None)
    try:
        from pip_api.config import get_settings

        get_settings.cache_clear()
    except Exception as _csr_exc:
        swallow(_csr_exc, "scripts/section_population_inventory")
    import pip_bridge  # noqa: F401 — applies pip_bridge Ollama defaults when key present

    try:
        from pip_api.adapters.llm import gateway

        p = gateway().provider
        return f"{getattr(p, 'name', 'ollama')} · {getattr(p, 'model', model)}"
    except Exception as e:
        return f"ollama · {model} (gateway: {e})"


def _status(text, *, source: str = "") -> dict:
    s = (str(text) if text is not None else "").strip()
    if hasattr(text, "value"):
        source = getattr(text, "source", source) or source
        s = (text.value or "").strip()
    if not s or s in ("—", "-"):
        return {"status": "Empty / not wired", "chars": 0, "source": source or "—"}
    low = s.lower()
    if any(m in low for m in ("[to be entered", "not applicable.", "todo")) and len(s) < 120:
        st = "Gated / placeholder"
    elif len(s) < 40:
        st = "Partial"
    else:
        st = "Populated"
    return {"status": st, "chars": len(s), "source": source or "build", "preview": s[:120]}


def inventory_package(cfg: dict, *, use_llm: bool = True, llm_detail: str = "") -> tuple[list[dict], dict]:
    import pip_bridge
    import csr_assembly
    import csr_builder
    import csr_sections_56
    import csr_subsection_tlf_coverage as cov
    import csr_synopsis
    import study_package_gate as spg

    proto = pip_bridge.extract_pdf(cfg["protocol"].read_bytes(), cfg["protocol"].name)
    sap = None
    if cfg.get("sap") and Path(cfg["sap"]).exists():
        sap = pip_bridge.extract_pdf(Path(cfg["sap"]).read_bytes(), Path(cfg["sap"]).name)
    tlf = pip_bridge.extract_pdf(cfg["tlf"].read_bytes(), cfg["tlf"].name)

    docs = [{"kind": "protocol", "name": cfg["protocol"].name, "result": proto}]
    if sap:
        docs.append({"kind": "sap", "name": cfg["sap"].name, "result": sap})
    docs.append({"kind": "tlf", "name": cfg["tlf"].name, "result": tlf})

    assess = spg.assess_package(docs)
    canon = spg.canonical_fingerprint(proto)

    tp = csr_builder.build_csr_title_page(proto, use_llm=use_llm)
    syn = csr_synopsis.build_csr_synopsis(proto, title_page=tp, sap_result=sap, use_llm=use_llm)
    abbr = csr_assembly.abbreviations_table([proto, sap, tlf] if sap else [proto, tlf], use_llm=False)
    obj = csr_assembly.objectives_content(proto)
    soa = csr_assembly.schedule_of_assessments(proto)
    sap_951 = csr_assembly.sap_analysis_items(sap) if sap else csr_assembly.sap_analysis_items(proto)
    tlf_items = csr_assembly.tlf_items(tlf) or csr_assembly.extract_sn_tables(tlf) or []
    tlf_items, _ = csr_assembly.dedupe_tlf_items(tlf_items)
    sec5 = csr_sections_56.extract_section5_subs(proto, tp)
    pers6 = csr_sections_56.extract_section6_personnel(tp, proto)

    coverage = cov.build_subsection_tlf_coverage(tlf_items)
    placed = [k for k, v in coverage.items() if v.status == "placed" and v.expects_observed_tlf]
    pending = [k for k, v in coverage.items() if v.status == "pending" and v.expects_observed_tlf]

    rows: list[dict] = []

    def add(section, field, val, source=""):
        r = _status(val, source=source)
        rows.append({"section": section, "field": field, **r})

    for key, label in csr_builder.FIELD_LABELS.items():
        add("§1 Title", label, tp.get(key), tp.get(key).source if tp.get(key) else "")

    import csr_synopsis as cs

    for key, label in cs.SYNOPSIS_FIELDS.items():
        add("§2 Synopsis", label, syn.get(key), syn.get(key).source if syn.get(key) else "")

    add("§4", "Abbreviations (row count)", f"{len(abbr)} rows", "protocol scan")
    for node in sec5 or []:
        add("§5", node.get("title", "5.x"), node.get("body") or node.get("content"), "protocol")
    for role, val in (pers6 or {}).items():
        add("§6", role, val, "protocol/manual")

    add("§7", "Introduction (full)", tp.introduction)
    add("§7.1", "Therapeutic area", tp.therapeutic_area)
    add("§7.2", "Rationale", tp.rationale)
    add("§8", "Study objectives", obj)
    add("§9.1", "Overall study design", tp.study_design)
    add("§9.1.1", "Study timing", tp.study_timing)
    add("§9.1.2", "Study location", tp.study_location)
    add("§9.2", "Discussion of design", "—", "export-time / extract")
    add("§9.3.1", "Inclusion criteria", tp.inclusion)
    add("§9.3.2", "Exclusion criteria", tp.exclusion)
    add("§9.4", "Treatments", tp.treatments if not isinstance(tp.treatments, dict) else tp.treatments)
    add("§9.5.1", "Schedule of assessments", f"{(soa.markdown or '').count('data:image')} SoA image(s)" if soa else "none", "protocol")
    add("§9.5", "Section 9.5 bundle", str(tp.section95)[:4000] if tp.section95 else "", "protocol+SAP")
    add("§9.6", "Data quality", tp.data_quality)
    add("§9.7.1", "Statistical methods (SAP lift)", "\n".join(getattr(x, "name", str(x)) for x in (sap_951 or [])[:8]), "SAP/pages")
    add("§10", "Study population (plan)", tp.study_population_10)
    add("§11", "Efficacy narrative", str(tp.section11)[:3000], "protocol")
    add("§12.1", "Exposure evidence", "\n".join(getattr(b, "text", str(b))[:500] for b in (tp.section12_evidence or {}).get("exposure") or [])[:4000], "section12_evidence")
    add("§12.2.1", "AE framework", tp.adverse_events)
    add("§12.3", "SAEs", tp.serious_adverse_events)
    add("§12.4", "Deaths", tp.deaths)
    add("§12.5", "Laboratory (protocol)", str(tp.section12_labs)[:2000])
    add("§12.6", "Vitals (protocol)", str(tp.section12_vitals)[:2000])
    add("§13", "Discussion", "—", "not in build path")
    add("§14", "TLF table count", str(len(tlf_items)), "deterministic extract")

    for sec in sorted(coverage.keys(), key=lambda x: (len(x), x)):
        v = coverage[sec]
        if not v.expects_observed_tlf:
            continue
        add(
            f"§{sec} TLF",
            "Deterministic TLF match",
            f"{v.status}: {', '.join(v.matched_titles[:3]) or '—'}",
            "csr_subsection_tlf_coverage",
        )

    meta = {
        "package": cfg["label"],
        "package_status": assess.package_status,
        "can_generate": assess.can_generate()[0],
        "canonical_study_id": canon.get("study_id") or canon.get("protocol_number"),
        "embedded_sap": any(getattr(s, "logical_role", "") == "SAP" for s in assess.logical_sources),
        "tlf_identity": next((d.identity_status for d in assess.documents if d.source_type == "TLF"), "?"),
        "tlf_placed_subsections": placed,
        "tlf_pending_subsections": pending,
        "title_llm": bool(getattr(tp, "llm_used", False)),
        "use_llm": use_llm,
        "llm_backend": llm_detail or ("off" if not use_llm else "ollama"),
    }
    return rows, meta


def to_markdown(rows: list[dict], meta: dict) -> str:
    lines = [
        f"# Section population inventory — {meta['package']}",
        "",
        f"- **Package gate:** `{meta['package_status']}` · can_generate={meta['can_generate']}",
        f"- **Canonical study ID:** {meta['canonical_study_id']}",
        f"- **Embedded SAP in protocol PDF:** {meta['embedded_sap']}",
        f"- **TLF document identity:** {meta['tlf_identity']}",
        f"- **TLF coverage placed (expects results):** {', '.join(meta['tlf_placed_subsections']) or '—'}",
        f"- **TLF coverage pending (G4):** {', '.join(meta['tlf_pending_subsections'][:12]) or '—'}",
        f"- **LLM backend:** {meta.get('llm_backend', '?')} · title LLM used={meta['title_llm']}",
        "",
        "| Section | Field / artifact | Status | Chars | Source | Preview |",
        "| --- | --- | --- | ---: | --- | --- |",
    ]
    for r in rows:
        prev = (r.get("preview") or "").replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {r['section']} | {r['field']} | {r['status']} | {r['chars']} | {r.get('source','')} | {prev} |"
        )
    lines.append("")
    lines.append(
        "*Deterministic build path (Word export adds contexts, router bundles, TLF summaries when LLM enabled).*"
    )
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", choices=list(PACKAGES.keys()) + ["all"], default="all")
    ap.add_argument(
        "--model",
        default=os.getenv("OLLAMA_MODEL", "gemma4:31b"),
        help="Ollama model tag (default: gemma4:31b or OLLAMA_MODEL env)",
    )
    ap.add_argument(
        "--no-llm",
        action="store_true",
        help="Skip §1/§2 LLM (criteria extract may still fail without Ollama)",
    )
    ap.add_argument("--out-dir", type=Path, default=ROOT)
    args = ap.parse_args()
    use_llm = not args.no_llm
    llm_detail = configure_ollama(args.model) if use_llm else "off"
    if use_llm:
        print(f"LLM: {llm_detail}")
    names = list(PACKAGES.keys()) if args.package == "all" else [args.package]
    for name in names:
        cfg = PACKAGES[name]
        if not cfg["protocol"].exists() or not cfg["tlf"].exists():
            print(f"SKIP {name}: missing files")
            continue
        rows, meta = inventory_package(cfg, use_llm=use_llm, llm_detail=llm_detail)
        md = to_markdown(rows, meta)
        out = args.out_dir / f"SECTION_POPULATION_INVENTORY_{name}.md"
        out.write_text(md, encoding="utf-8")
        print(f"Wrote {out} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
