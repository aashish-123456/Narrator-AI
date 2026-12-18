"""Audit CSR sections 1–14 population for a protocol + TLF + SAP package.

Writes a markdown report with one table row per section/subsection.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

TLF = Path(r"C:\Users\aashish\Downloads\Tables and figures.pdf")
SAP = Path(r"C:\Users\aashish\Downloads\SAP_002(Common Warts).pdf")

PACKAGES = [
    ("COPD_mixed", Path(r"C:\Users\aashish\Downloads\Protocols\COPD.pdf")),
    ("HeartFailure_mixed", Path(r"C:\Users\aashish\Downloads\Protocols\Heart failure.pdf")),
]

OUT = ROOT / "CSR_sections_1_14_population_audit.md"

_GATED = re.compile(
    r"\[(?:to be completed|to be entered|tbe|not available|from study records|from trial)",
    re.I,
)


@dataclass
class Row:
    section: str
    subsection: str
    label: str
    status: str
    source: str
    preview: str


def _text(v) -> str:
    if v is None:
        return ""
    if hasattr(v, "value"):
        return (getattr(v, "value", "") or "").strip()
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, dict):
        parts = []
        for k, cv in v.items():
            t = _text(cv)
            if t:
                parts.append(f"{k}: {t[:400]}")
        return "\n".join(parts)
    if isinstance(v, list):
        return f"{len(v)} item(s)"
    return str(v).strip()


def _src(v) -> str:
    if hasattr(v, "source"):
        return getattr(v, "source", "") or ""
    return ""


def _classify(text: str, *, manual_expected: bool = False) -> str:
    t = (text or "").strip()
    if not t:
        return "Manual / empty" if manual_expected else "Empty"
    if _GATED.search(t):
        return "Partial (placeholder)"
    if manual_expected and len(t) < 120 and _GATED.search(t):
        return "Manual / empty"
    return "Populated"


def _preview(text: str, n: int = 100) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    if not t:
        return "—"
    if len(t) <= n:
        return t
    return t[: n - 1] + "…"


def _add(rows: list[Row], sec: str, sub: str, label: str, val, *, manual: bool = False) -> None:
    t = _text(val)
    rows.append(
        Row(
            section=sec,
            subsection=sub,
            label=label,
            status=_classify(t, manual_expected=manual),
            source=_src(val) if hasattr(val, "source") else ("manual" if manual else "build"),
            preview=_preview(t),
        )
    )


def audit_package(name: str, protocol_path: Path) -> tuple[list[Row], dict]:
    from pip_bridge import extract_pdf
    import csr_assembly
    import csr_builder
    import csr_figures
    import csr_sections_56
    import csr_synopsis
    import study_package_gate as spg

    print(f"\n=== {name}: extracting…")
    proto = extract_pdf(protocol_path.read_bytes(), protocol_path.name)
    tlf = extract_pdf(TLF.read_bytes(), TLF.name)
    sap = extract_pdf(SAP.read_bytes(), SAP.name)

    docs = [
        {"kind": "protocol", "name": protocol_path.name, "result": proto},
        {"kind": "sap", "name": SAP.name, "result": sap},
        {"kind": "tlf", "name": TLF.name, "result": tlf},
    ]
    assessment = spg.assess_package(docs)
    meta = {
        "protocol": protocol_path.name,
        "package_status": assessment.package_status,
        "can_generate": assessment.can_generate()[0],
    }

    print(f"=== {name}: building §1/§2 (LLM)…")
    tp = csr_builder.build_csr_title_page(proto, use_llm=True)
    syn = csr_synopsis.build_csr_synopsis(proto, title_page=tp, sap_result=sap, use_llm=True)

    print(f"=== {name}: protocol sections…")
    obj = csr_assembly.objectives_content(proto)
    soa = csr_assembly.schedule_of_assessments(proto)
    abbr = csr_assembly.abbreviations_table([proto, sap, tlf])
    sap_951 = csr_assembly.sap_analysis_items(sap) or []
    sec5 = csr_sections_56.extract_section5_subs(proto, tp)
    pers6 = csr_sections_56.extract_section6_personnel(tp, proto)

    tlf_items = csr_assembly.tlf_items(tlf) or []
    if not tlf_items:
        tlf_items = csr_assembly.extract_sn_tables(tlf) or []
    tlf_items, _drop = csr_assembly.dedupe_tlf_items(tlf_items)

    sctx = getattr(tp, "study_context", None)
    figs = csr_figures.collect_figures(proto, [tlf], sap, sctx)

    rows: list[Row] = []

    # Cover (template front)
    _add(rows, "Cover", "—", "Protocol date (cover)", tp.cover_date or "")

    # §1 Title Page
    for key, label in csr_builder.FIELD_LABELS.items():
        _add(rows, "1", "Title Page", label, tp.get(key), manual=key in ("study_dates", "date_of_report"))

    # §2 Synopsis
    for key, label in csr_synopsis.SYNOPSIS_FIELDS.items():
        _add(rows, "2", "Synopsis", label, syn.get(key), manual=key in csr_synopsis.MANUAL_FIELDS)

    _add(rows, "3", "—", "Table of contents", "", manual=True)

    _add(rows, "4", "Abbreviations", f"Abbreviation list ({len(abbr)} rows)", f"{len(abbr)} rows extracted")

    for i, node in enumerate(sec5, 1):
        _add(rows, "5", f"5.{i}", node.get("title") or f"5.{i}", node.get("body", ""))

    import csr_export

    for role, occ in [
        ("Principal Investigator", 1),
        ("Principal Investigator", 2),
        ("Sponsor", 1),
        ("Sponsor", 2),
        ("Project Managers", 1),
        ("Medical Adviser", 1),
    ]:
        k = csr_export.personnel_key(role, occ)
        _add(rows, "6", "Table II", role + (f" #{occ}" if occ > 1 or role == "Sponsor" else ""), pers6.get(k, ""))

    _add(rows, "7", "7", "Introduction", tp.introduction)
    _add(rows, "7", "7.1", "Therapeutic area", tp.therapeutic_area)
    _add(rows, "7", "7.2", "Rationale", tp.rationale)

    _add(rows, "8", "—", "Study objectives", obj)

    _add(rows, "9", "9.1", "Overall study design", tp.study_design)
    _add(rows, "9", "9.1.1", "Study timing / duration", tp.study_timing)
    _add(rows, "9", "9.1.2", "Study location", tp.study_location)
    _add(rows, "9", "9.3", "Inclusion criteria", tp.inclusion)
    _add(rows, "9", "9.3", "Exclusion criteria", tp.exclusion)
    for tk, tv in (tp.treatments or {}).items():
        _add(rows, "9", "9.4", f"Treatments — {tk}", tv)
    for sk, blocks in (tp.section95 or {}).items():
        _add(rows, "9", sk, f"§{sk} protocol narrative", _text(blocks))
    _add(rows, "9", "9.5.1", "Schedule of assessments", soa)
    _add(rows, "9", "9.6", "Data quality assurance", tp.data_quality)
    _add(
        rows,
        "9",
        "9.7",
        f"SAP statistical analyses ({SAP.name})",
        f"{len(sap_951)} SAP item(s)" if sap_951 else "",
    )
    for j, it in enumerate(sap_951[:6]):
        _add(rows, "9", "9.7.x", getattr(it, "name", str(it)), getattr(it, "markdown", "")[:500])

    sp10 = tp.study_population_10 or {}
    for k, v in sp10.items():
        _add(rows, "10", k, f"Study population — {k}", v)

    for k, blocks in (tp.section11 or {}).items():
        _add(rows, "11", k, f"Efficacy evaluations — {k}", _text(blocks))

    _add(rows, "12", "12.1", "Concomitant therapies", tp.concomitant_therapies)
    _add(rows, "12", "12.2.1", "Adverse events framework", tp.adverse_events)
    _add(rows, "12", "12.3", "Serious adverse events", tp.serious_adverse_events)
    _add(rows, "12", "12.4", "Deaths", tp.deaths)
    for k, ev in (tp.section12_evidence or {}).items():
        _add(rows, "12", k, f"Verbatim evidence — {k}", _text(ev))

    _add(rows, "13", "—", "Discussion & conclusions (content build)", "", manual=True)

    _add(
        rows,
        "14",
        "TLF",
        f"Tables / listings ({TLF.name})",
        f"{len(tlf_items)} table(s)/listing(s)",
    )
    for j, it in enumerate(tlf_items[:8]):
        _add(rows, "14", f"TLF.{j+1}", getattr(it, "name", "?"), getattr(it, "markdown", "")[:300])
    if len(tlf_items) > 8:
        rows.append(
            Row("14", "TLF+", f"… +{len(tlf_items)-8} more", "Populated", "tlf", f"{len(tlf_items)-8} additional TLF items")
        )

    _add(rows, "14", "Figures", f"Figures collected", f"{len(figs)} figure(s)")

    rows.insert(
        0,
        Row(
            "Package",
            "Step 0",
            "Study package integrity",
            assessment.package_status,
            "gate",
            f"can_generate={assessment.can_generate()[0]}",
        ),
    )
    return rows, meta


def _md_table(rows: list[Row]) -> str:
    lines = [
        "| Section | Subsection | Content | Status | Source | Preview |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| {r.section} | {r.subsection} | {r.label} | {r.status} | {r.source} | {r.preview} |"
        )
    return "\n".join(lines)


def main() -> None:
    parts = [
        "# CSR Sections 1–14 — population audit",
        "",
        "Same TLF and SAP for both runs (mixed package):",
        f"- TLF: `{TLF}`",
        f"- SAP: `{SAP}`",
        "",
    ]

    for pkg_name, proto_path in PACKAGES:
        if not proto_path.is_file():
            parts.append(f"## {pkg_name}\n\n**Missing protocol:** `{proto_path}`\n")
            continue
        rows, meta = audit_package(pkg_name, proto_path)
        parts += [
            f"## {pkg_name}",
            "",
            f"- **Protocol:** `{meta['protocol']}`",
            f"- **Package gate:** {meta['package_status']} (strict generate OK: {meta['can_generate']})",
            "",
            _md_table(rows),
            "",
        ]

    OUT.write_text("\n".join(parts), encoding="utf-8")
    print("Wrote", OUT)


if __name__ == "__main__":
    main()
