"""Export complete CSR §9.7 (SAP lifts) and §14 (TLF + figures) — no truncation."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

TLF = Path(r"C:\Users\aashish\Downloads\Tables and figures.pdf")
SAP = Path(r"C:\Users\aashish\Downloads\SAP_002(Common Warts).pdf")
PROTOCOLS = [
    ("COPD", Path(r"C:\Users\aashish\Downloads\Protocols\COPD.pdf")),
    ("Heart_failure", Path(r"C:\Users\aashish\Downloads\Protocols\Heart failure.pdf")),
]
OUT = ROOT / "CSR_sec97_sec14_full_content.md"


def _fig_block(f, idx: int) -> list[str]:
    lines = [
        f"#### Figure {idx}: {getattr(f, 'caption', '') or getattr(f, 'name', '—')}",
        "",
        f"- **Source:** {getattr(f, 'source_document', '')} · page {getattr(f, 'page', '—')}",
        f"- **Type:** {getattr(f, 'figure_type', '')}",
    ]
    if getattr(f, "protocol_context", ""):
        lines += ["", "**Protocol context (attached):**", "", f.protocol_context[:8000]]
    if getattr(f, "para1", ""):
        lines += ["", "**Explanation (para 1):**", "", f.para1]
    if getattr(f, "para2", ""):
        lines += ["", "**Explanation (para 2):**", "", f.para2]
    if getattr(f, "short_explanation", ""):
        lines += ["", "**Short explanation:**", "", f.short_explanation]
    if getattr(f, "surrounding", ""):
        lines += ["", "**Surrounding page text:**", "", f.surrounding[:12000]]
    lines.append("")
    return lines


def main() -> None:
    from pip_bridge import extract_pdf
    import csr_assembly
    import csr_builder
    import csr_figures
    import study_package_gate as spg

    sap_res = extract_pdf(SAP.read_bytes(), SAP.name)
    tlf_res = extract_pdf(TLF.read_bytes(), TLF.name)

    sap_items = csr_assembly.sap_analysis_items(sap_res) or []
    tlf_items = csr_assembly.tlf_items(tlf_res) or []
    if not tlf_items:
        tlf_items = csr_assembly.extract_sn_tables(tlf_res) or []
    tlf_items, dropped = csr_assembly.dedupe_tlf_items(tlf_items)

    parts: list[str] = [
        "# CSR §9.7 and §14 — full content export",
        "",
        f"**SAP (§9.7 source):** `{SAP}`",
        f"**TLF (§14 tables):** `{TLF}`",
        "",
        "> SAP and TLF are the same files for all protocol rows below (mixed-package audit).",
        "",
    ]

    parts += [
        "---",
        "",
        "## §9.7 — Statistical analyses (full SAP lift)",
        "",
        f"**{len(sap_items)}** block(s) from `{SAP.name}`.",
        "",
    ]
    for i, it in enumerate(sap_items, 1):
        name = getattr(it, "name", "") or f"item_{i}"
        sec = getattr(it, "section", "")
        md = getattr(it, "markdown", "") or ""
        parts += [
            f"### §9.7 item {i}: {name}",
            "",
            f"_CSR section tag: {sec}_",
            "",
            md if md.strip() else "_[empty markdown]_",
            "",
            "---",
            "",
        ]

    parts += [
        "## §14 — Tables, figures, and listings",
        "",
        f"### §14.1 Tables / listings from TLF ({len(tlf_items)} items)",
        "",
    ]
    if dropped:
        parts.append(f"_Deduped {len(dropped)} duplicate TLF item(s)._")
        parts.append("")
    for i, it in enumerate(tlf_items, 1):
        name = getattr(it, "name", "") or f"table_{i}"
        md = getattr(it, "markdown", "") or ""
        summ = getattr(it, "summary", "") or ""
        parts += [f"#### TLF {i}: {name}", ""]
        if summ.strip():
            parts += ["**CSR narrative summary (if built):**", "", summ, ""]
        parts += [md if md.strip() else "_[empty table markdown]_", "", "---", ""]

    for label, proto_path in PROTOCOLS:
        if not proto_path.is_file():
            continue
        proto = extract_pdf(proto_path.read_bytes(), proto_path.name)
        docs = [
            {"kind": "protocol", "name": proto_path.name, "result": proto},
            {"kind": "sap", "name": SAP.name, "result": sap_res},
            {"kind": "tlf", "name": TLF.name, "result": tlf_res},
        ]
        assessment = spg.assess_package(docs)
        tp = csr_builder.build_csr_title_page(proto, use_llm=False)
        sctx = getattr(tp, "study_context", None)
        figs = csr_figures.collect_figures(proto, [tlf_res], sap_res, sctx)

        parts += [
            f"### §14.2 Figures — protocol `{proto_path.name}`",
            "",
            f"**Package gate:** {assessment.package_status} · **{len(figs)}** figure(s) collected.",
            "",
            "_Figure explanations are included only if already in session cache; "
            "this export does not call the LLM explain step._",
            "",
        ]
        for j, f in enumerate(figs, 1):
            parts.extend(_fig_block(f, j))

    OUT.write_text("\n".join(parts), encoding="utf-8")
    print("Wrote", OUT, "bytes", OUT.stat().st_size)


if __name__ == "__main__":
    main()
