"""One-off export: per-section CSR content from COPD + TLF + SAP_002 (warts)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

PATHS = {
    "protocol": Path(r"C:\Users\aashish\Downloads\Protocols\COPD.pdf"),
    "tlf": Path(r"C:\Users\aashish\Downloads\Tables and figures.pdf"),
    "sap": Path(r"C:\Users\aashish\Downloads\SAP_002(Common Warts).pdf"),
}
OUT = ROOT / "COPD_mixed_package_sections_export.md"


def _trunc(s: str, n: int = 4000) -> str:
    s = (s or "").strip()
    if len(s) <= n:
        return s
    return s[: n - 3] + "..."


def _csr_val(v) -> str:
    if v is None:
        return ""
    if hasattr(v, "value"):
        return (getattr(v, "value", "") or "").strip()
    if isinstance(v, dict):
        parts = []
        for k, cv in v.items():
            if hasattr(cv, "value"):
                t = (cv.value or "").strip()
                if t:
                    parts.append(f"**{k}:** {t[:2000]}")
        return "\n\n".join(parts)
    return str(v)[:4000]


def main() -> None:
    from pip_bridge import extract_pdf
    import csr_builder
    import csr_synopsis
    import csr_assembly
    import csr_sections_56
    import study_package_gate as spg

    print("Extracting PDFs…")
    proto = extract_pdf(PATHS["protocol"].read_bytes(), PATHS["protocol"].name)
    tlf = extract_pdf(PATHS["tlf"].read_bytes(), PATHS["tlf"].name)
    sap = extract_pdf(PATHS["sap"].read_bytes(), PATHS["sap"].name)

    docs = [
        {"kind": "protocol", "name": PATHS["protocol"].name, "result": proto},
        {"kind": "sap", "name": PATHS["sap"].name, "result": sap},
        {"kind": "tlf", "name": PATHS["tlf"].name, "result": tlf},
    ]
    assessment = spg.assess_package(docs)
    ok, block = assessment.can_generate()

    use_llm = True
    print("Building title page + synopsis (LLM=%s)…" % use_llm)
    tp = csr_builder.build_csr_title_page(proto, use_llm=use_llm)
    syn = csr_synopsis.build_csr_synopsis(proto, title_page=tp, sap_result=sap, use_llm=use_llm)

    all_docs = [proto, sap, tlf]
    abbr = csr_assembly.abbreviations_table(all_docs)
    obj = csr_assembly.objectives_content(proto)
    soa = csr_assembly.schedule_of_assessments(proto)
    sap_951 = csr_assembly.sap_analysis_items(sap)
    tlf_items = csr_assembly.tlf_items(tlf)
    if not tlf_items:
        tlf_items = csr_assembly.extract_sn_tables(tlf) or []

    lines: list[str] = [
        "# CSR section population export — mixed package",
        "",
        "**Sources:**",
        f"- Protocol: `{PATHS['protocol']}`",
        f"- TLF: `{PATHS['tlf']}`",
        f"- SAP: `{PATHS['sap']}`",
        "",
        "## Study package integrity (Step 0)",
        "",
        f"- **Status:** {assessment.package_status}",
        f"- **Can generate (strict):** {ok}",
        f"- **Block reason:** {block or '—'}",
        f"- **Canonical:** `{json.dumps(assessment.canonical, default=str)[:800]}`",
        "",
    ]
    for d in assessment.documents:
        lines.append(
            f"- {d.source_type} `{d.filename}` → **{d.identity_status}**"
            + (f" ({', '.join(d.mismatched_fields)})" if d.mismatched_fields else "")
        )
    lines.append("")
    lines.append(
        "> With this mix, SAP/TLF are FOREIGN vs COPD 208657 — synopsis stats/eval may "
        "pull COPD from protocol; SAP warts content must not override without diagnostic mode."
    )
    lines.append("")

    lines += ["---", "", csr_builder.render_markdown(tp), "", "---", "",
              csr_synopsis.synopsis_markdown(syn), ""]

    audit = csr_synopsis.self_audit(syn, tp)
    if audit:
        lines += ["### Synopsis self-audit", ""] + [f"- {a}" for a in audit] + [""]

    sections = [
        ("§4 List of Abbreviations", f"{len(abbr)} rows — first 30 shown",
         csr_assembly.abbreviations_markdown(abbr[:30]) if abbr else "_empty_"),
        ("§7 Introduction (protocol)", "", _csr_val(tp.introduction) or "_not extracted_"),
        ("§7.1 Therapeutic area", "", _csr_val(tp.therapeutic_area)),
        ("§7.2 Rationale", "", _trunc(_csr_val(tp.rationale), 6000)),
        ("§8 Study objectives", "", _csr_val(obj) or "_not extracted_"),
        ("§9.1 Overall study design", "", _csr_val(tp.study_design)),
        ("§9.1.1 Study timing / duration", "", _csr_val(tp.study_timing)),
        ("§9.1.2 Study location", "", _csr_val(tp.study_location)),
        ("§9.3 Inclusion criteria (verbatim)", "", _trunc(_csr_val(tp.inclusion), 8000)),
        ("§9.3 Exclusion criteria (verbatim)", "", _trunc(_csr_val(tp.exclusion), 8000)),
        ("§9.4 Treatments", "", _csr_val(tp.treatments)),
        ("§9.5.1 Schedule of assessments", "", _trunc(_csr_val(soa), 8000)),
        ("§9.5 Efficacy & safety variables (§9.5.3)", "", _trunc(str(tp.section95)[:8000], 8000)),
        ("§9.6 Data quality assurance", "", _csr_val(tp.data_quality)),
        ("§9.7.1 Statistical analyses (SAP_002 — FOREIGN vs COPD; shown for reference only)", "",
         _trunc("\n".join(
             f"- **{getattr(x, 'name', x)}**" for x in (sap_951 or [])[:8]), 12000)
         or "_no SAP §3.10/3.11 items matched_"),
        ("§10 Study population (protocol plan)", "", _csr_val(tp.study_population_10)),
        ("§11 Efficacy evaluations (protocol narrative)", "", _trunc(str(tp.section11)[:6000], 6000)),
        ("§12.1 Concomitant / exposure (protocol)", "", _csr_val(tp.concomitant_therapies)),
        ("§12.2.1 Adverse events framework (protocol)", "", _trunc(_csr_val(tp.adverse_events), 5000)),
        ("§12.3 Serious adverse events (protocol)", "", _trunc(_csr_val(tp.serious_adverse_events), 4000)),
        ("§12.4 Deaths (protocol)", "", _trunc(_csr_val(tp.deaths), 4000)),
        ("§12 Section 12 evidence blocks (verbatim headings)", "",
         _trunc(json.dumps({k: (v[:500] if isinstance(v, str) else str(v)[:500])
                            for k, v in (tp.section12_evidence or {}).items()}, indent=0), 8000)),
    ]

    for title, subtitle, body in sections:
        lines += ["---", "", f"## {title}", ""]
        if subtitle:
            lines.append(f"_{subtitle}_")
            lines.append("")
        lines.append(body or "_[empty / gated]_")
        lines.append("")

    sec5 = csr_sections_56.extract_section5_subs(proto, tp)
    pers6 = csr_sections_56.extract_section6_personnel(tp, proto)
    lines += [
        "---",
        "",
        "## §5 Ethics and Regulatory Approval (protocol extract + manual gaps)",
        "",
        "_Sub-sections match CSR Composer seeds; empty slots are for manual fill._",
        "",
        csr_sections_56.section5_markdown_for_export(sec5),
        "",
        "---",
        "",
        "## §6 Principal study personnel (protocol pre-fill where available)",
        "",
        csr_sections_56.section6_personnel_markdown(pers6),
        "",
    ]

    lines += ["---", "", "## TLF package (`Tables and figures.pdf`)", ""]
    lines.append(f"**{len(tlf_items)}** table(s)/figure(s) detected.")
    lines.append("")
    for i, it in enumerate(tlf_items[:20]):
        name = getattr(it, "name", None) or it.get("name", f"item_{i}")
        md = getattr(it, "markdown", None) or it.get("markdown", "")
        lines += [f"### {name}", "", _trunc(md, 2500), ""]
    if len(tlf_items) > 20:
        lines.append(f"_… and {len(tlf_items) - 20} more TLF items._")
    lines.append("")

    lines += [
        "---",
        "",
        "## Build metadata",
        "",
        f"- Title page LLM used: {getattr(tp, 'llm_used', False)}",
        f"- Title page LLM error: {getattr(tp, 'error', '') or '—'}",
        f"- Cover date: {tp.cover_date or '—'}",
        f"- Protocol field: {_csr_val(tp.get('protocol'))}",
    ]

    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("Wrote", OUT, "chars", OUT.stat().st_size)


if __name__ == "__main__":
    main()
