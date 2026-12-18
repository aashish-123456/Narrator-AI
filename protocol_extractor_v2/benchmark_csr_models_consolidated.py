"""Full §1–§14-style inventory: what each model populated (COPD mixed package).

Outputs:
  CSR_MODEL_CONSOLIDATED_TABLE.md   — master comparison table
  CSR_MODEL_CONSOLIDATED_DETAILS.md — side-by-side where content differs
  CSR_MODEL_CONSOLIDATED.json       — machine-readable rows
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from csr_exc import swallow

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

PATHS = {
    "protocol": Path(r"C:\Users\aashish\Downloads\Protocols\COPD.pdf"),
    "tlf": Path(r"C:\Users\aashish\Downloads\Tables and figures.pdf"),
    "sap": Path(r"C:\Users\aashish\Downloads\SAP_002(Common Warts).pdf"),
}
MODELS = ("gemma4:31b", "gpt-oss:20b")


@dataclass
class PopCell:
    status: str = "Empty"
    chars: int = 0
    source: str = ""
    preview: str = ""
    full: str = ""


@dataclass
class BuildSnapshot:
    model: str
    wall_sec: float = 0.0
    tp_llm_used: bool = False
    tp_error: str = ""
    cells: dict[str, PopCell] = field(default_factory=dict)


def _set_model(name: str) -> None:
    os.environ["LLM_PROVIDER"] = "ollama"
    os.environ["OLLAMA_MODEL"] = name
    os.environ.setdefault("OLLAMA_BASE_URL", "https://ollama.com")
    try:
        from pip_api.config import get_settings

        get_settings.cache_clear()
    except Exception as _csr_exc:
        swallow(_csr_exc, "benchmark_csr_models_consolidated")


def _cell(text: Any, *, source: str = "protocol/extract", gated_markers: tuple[str, ...] = (
    "[to be entered", "Not applicable.", "Not stated", "[To be entered",
)) -> PopCell:
    if text is None:
        return PopCell(status="Empty", source=source)
    if hasattr(text, "value"):
        source = getattr(text, "source", source) or source
        text = text.value
    if isinstance(text, dict):
        parts = []
        for k, v in text.items():
            if hasattr(v, "value") and (v.value or "").strip():
                parts.append(f"{k}: {v.value}")
            elif isinstance(v, str) and v.strip():
                parts.append(f"{k}: {v}")
        text = "\n".join(parts)
    s = (str(text) or "").strip()
    if not s:
        return PopCell(status="Empty / gated", source=source)
    low = s.lower()
    if any(m.lower() in low for m in gated_markers) and len(s) < 120:
        st = "Gated placeholder"
    elif len(s) < 40:
        st = "Partial"
    else:
        st = "Populated"
    return PopCell(status=st, chars=len(s), source=source, preview=s[:280], full=s)


def _title_fields(tp) -> dict[str, PopCell]:
    import csr_builder

    out = {}
    for key in csr_builder.PROTOCOL_FIELDS:
        cv = tp.get(key)
        out[f"1 / Title Page / {csr_builder.FIELD_LABELS.get(key, key)}"] = _cell(
            cv, source=cv.source if cv else "—"
        )
    for key in ("gcp_statement", "study_dates", "date_of_report"):
        cv = tp.get(key)
        out[f"1 / Title Page / {csr_builder.FIELD_LABELS.get(key, key)}"] = _cell(cv, source=cv.source)
    return out


def _synopsis_fields(syn) -> dict[str, PopCell]:
    import csr_synopsis as cs

    out = {}
    for key, label in cs.SYNOPSIS_FIELDS.items():
        cv = syn.get(key)
        out[f"2 / Synopsis / {label}"] = _cell(cv, source=cv.source if cv else "—")
    return out


def _sec5_cells(sec5: list[dict]) -> dict[str, PopCell]:
    out = {}
    for node in sec5 or []:
        title = node.get("title") or node.get("heading") or "5.x"
        body = node.get("body") or node.get("content") or ""
        out[f"5 / {title}"] = _cell(body, source="protocol")
    return out


def _sec6_cells(pers6: dict) -> dict[str, PopCell]:
    out = {}
    for role, val in (pers6 or {}).items():
        out[f"6 / Personnel / {role}"] = _cell(val, source="protocol/manual")
    return out


def _context_cells(contexts: dict) -> dict[str, PopCell]:
    out = {}
    for sec, cp in sorted((contexts or {}).items(), key=lambda x: x[0]):
        st = getattr(cp, "status", "") or ""
        src = "LLM+protocol" if st == "GENERATED" else ("fallback" if st == "FALLBACK" else st)
        out[f"{sec} / Planned context (Protocol+SAP)"] = _cell(
            getattr(cp, "text", ""), source=src
        )
    return out


def _tlf_summary_cells(items: list, summaries: dict[str, str]) -> dict[str, PopCell]:
    out = {}
    for it in items:
        key = getattr(it, "key", None) or getattr(it, "name", "TLF")
        name = getattr(it, "name", None) or key
        summ = summaries.get(key, "") or getattr(it, "summary", "") or ""
        out[f"TLF summary / {name}"] = _cell(summ, source="LLM+TLF")
    return out


def build_snapshot(model: str, proto, sap, tlf) -> BuildSnapshot:
    import csr_assembly
    import csr_builder
    import csr_context_synth
    import csr_sections_56
    import csr_synopsis
    import pip_bridge  # noqa: F401

    snap = BuildSnapshot(model=model)
    t0 = time.perf_counter()
    _set_model(model)

    tp = csr_builder.build_csr_title_page(proto, use_llm=True)
    syn = csr_synopsis.build_csr_synopsis(proto, title_page=tp, sap_result=sap, use_llm=True)
    snap.tp_llm_used = bool(getattr(tp, "llm_used", False))
    snap.tp_error = (getattr(tp, "error", "") or "").strip()

    all_docs = [proto, sap, tlf]
    abbr = csr_assembly.abbreviations_table(all_docs, use_llm=True)
    obj = csr_assembly.objectives_content(proto)
    soa = csr_assembly.schedule_of_assessments(proto)
    sap_951 = csr_assembly.sap_analysis_items(sap)
    tlf_items = csr_assembly.tlf_items(tlf) or csr_assembly.extract_sn_tables(tlf) or []
    tlf_items, _ = csr_assembly.dedupe_tlf_items(tlf_items)

    sec5 = csr_sections_56.extract_section5_subs(proto, tp)
    pers6 = csr_sections_56.extract_section6_personnel(tp, proto)

    import csr_tlf_placement_gate as _tg
    import study_package_gate as spg

    canon = spg.canonical_fingerprint(proto)
    tlf_st = spg.classify_document(
        canon, tlf, source_type="TLF",
        document_id=getattr(tlf, "document_id", "tlf"),
        filename=getattr(tlf, "filename", "tlf.pdf"),
    ).identity_status

    glossary = csr_assembly.abbreviation_glossary(all_docs)
    summaries: dict[str, str] = {}
    gate_blocked = gate_allowed = summarized = routing_leaks = 0
    for it in tlf_items:
        k = getattr(it, "key", it.name)
        gate = _tg.assess_tlf_table(
            canon, it.name, it.markdown, package_doc_status=tlf_st,
        )
        if gate.would_block:
            gate_blocked += 1
        if gate.allowed:
            gate_allowed += 1
            s = csr_assembly.summarize_table(
                it.name, it.markdown, glossary=glossary,
                canonical=canon, tlf_package_status=tlf_st,
            )
            summaries[k] = s
            if s:
                summarized += 1
                if re.search(r"supports\s+Section", s, re.I):
                    routing_leaks += 1
        else:
            summaries[k] = ""

    contexts: dict = {}
    for top in ("10", "11", "12"):
        try:
            contexts.update(
                csr_context_synth.build_section_contexts(
                    top, proto, sap, tlf_by_section={}, use_llm=True
                )
            )
        except Exception as _csr_exc:
            swallow(_csr_exc, "benchmark_csr_models_consolidated")

    cells: dict[str, PopCell] = {}
    cells.update(_title_fields(tp))
    cells.update(_synopsis_fields(syn))
    cells[f"4 / Abbreviations table"] = _cell(
        f"{len(abbr)} rows", source="protocol+LLM" if abbr else "—"
    )
    cells.update(_sec5_cells(sec5))
    cells.update(_sec6_cells(pers6))

    body_sections = [
        ("7 / Introduction (full)", tp.introduction),
        ("7.1 / Therapeutic area", tp.therapeutic_area),
        ("7.2 / Rationale", tp.rationale),
        ("8 / Study objectives", obj),
        ("9.1 / Overall study design", tp.study_design),
        ("9.1.1 / Study timing", tp.study_timing),
        ("9.1.2 / Study location", tp.study_location),
        ("9.2 / Discussion of study design", _cell("—", source="export-time only")),
        ("9.3.1 / Inclusion criteria", tp.inclusion),
        ("9.3.2 / Exclusion criteria", tp.exclusion),
        ("9.3.3 / Withdrawal", _cell("—", source="not extracted in build path")),
        ("9.4 / Treatments", tp.treatments),
        (
            "9.4.7 / Prior and concomitant therapy",
            tp.treatments.get("prior_concomitant")
            if isinstance(tp.treatments, dict)
            else _cell("—", source="9.4 extract"),
        ),
        (
            "9.5.1 / Schedule of assessments (SoA images)",
            _cell(
                (
                    f"{(soa.markdown or '').count('data:image')} page image(s) embedded"
                    f" (~{len(soa.markdown or '') // 1000}k chars image payload, not prose)"
                    if soa is not None
                    else "no SoA detected"
                ),
                source="protocol image render",
            ),
        ),
        ("9.5.1 / Efficacy & safety assessments", _cell(str(tp.section95)[:8000], source="protocol")),
        ("9.5.2 / Appropriateness", _cell("—", source="template/export")),
        ("9.5.3 / Efficacy variables", _cell(str(tp.section95)[:4000], source="protocol")),
        ("9.6 / Data quality assurance", tp.data_quality),
        ("9.7.1 / Statistical methods (SAP lift)", _cell(
            "\n".join(getattr(x, "name", str(x)) for x in (sap_951 or [])[:12]),
            source="SAP (foreign in this package)",
        )),
        ("9.8.1 / Protocol amendments", _cell("—", source="see protocol amendment section")),
        ("10 / Study population (plan)", tp.study_population_10),
        ("10.1 / Disposition (results)", _cell("[to be entered — TLF]", source="gated")),
        ("10.2 / Protocol deviations", _cell("[to be entered — TLF]", source="gated")),
        ("11 / Efficacy (protocol narrative)", _cell(str(tp.section11)[:6000], source="protocol")),
        ("11.1 / Analysis sets", _cell("—", source="SAP/TLF")),
        ("11.2 / Baseline characteristics", _cell("—", source="TLF")),
        ("11.5 / Efficacy results", _cell("—", source="TLF")),
        ("12 / Safety preamble", _cell("—", source="protocol+TLF")),
        (
            "12.1 / Extent of exposure (protocol evidence)",
            _cell(
                "\n".join(
                    getattr(b, "text", str(b))[:1200]
                    for b in (tp.section12_evidence or {}).get("exposure") or []
                )[:6000],
                source="section12_evidence",
            ),
        ),
        ("12.2.1 / AE framework", tp.adverse_events),
        ("12.3 / SAEs", tp.serious_adverse_events),
        ("12.4 / Deaths", tp.deaths),
        ("12.5 / Laboratory", _cell(str(tp.section12_labs)[:3000], source="protocol")),
        ("12.6 / Vitals & PE", _cell(str(tp.section12_vitals)[:3000], source="protocol")),
        ("12.7 / Safety conclusions", _cell("—", source="synthesis/TLF")),
        ("13 / Discussion", _cell("—", source="post-results LLM")),
        ("14 / TLF inventory", _cell(f"{len(tlf_items)} items", source="deterministic")),
    ]
    for label, val in body_sections:
        if isinstance(val, PopCell):
            cells[label] = val
        else:
            cells[label] = _cell(val)

    cells.update(_context_cells(contexts))
    cells.update(_tlf_summary_cells(tlf_items, summaries))

    meta_opens = sum(
        1
        for cp in contexts.values()
        if re.match(r"This (section|subsection) evaluates", (getattr(cp, "text", "") or ""), re.I)
    )
    cells["GATE / TLF package identity"] = _cell(tlf_st, source="study_package_gate")
    cells["GATE / TLF would block (advisory)"] = _cell(
        str(gate_blocked), source="CSR_ENFORCE_TLF_IDENTITY=1 to enforce"
    )
    cells["GATE / TLF tables summarized"] = _cell(str(summarized), source="allowed only")
    cells["GATE / Summaries leaking 'supports Section'"] = _cell(str(routing_leaks), source="G6/G5")
    cells["GATE / Contexts with banned meta open"] = _cell(str(meta_opens), source="G6")

    snap.extra = {
        "tlf_package_status": tlf_st,
        "tlf_gate_blocked": gate_blocked,
        "tlf_gate_allowed": gate_allowed,
        "tlf_summarized": summarized,
        "routing_leaks": routing_leaks,
        "meta_context_opens": meta_opens,
    }

    snap.cells = cells
    snap.wall_sec = round(time.perf_counter() - t0, 1)
    return snap


def _all_keys(snaps: list[BuildSnapshot]) -> list[str]:
    keys: set[str] = set()
    for s in snaps:
        keys.update(s.cells)
    return sorted(keys, key=_sort_key)


def _sort_key(k: str) -> tuple:
    parts = k.replace("TLF", "99.9").split("/")
    head = parts[0].strip()
    try:
        if head.startswith("99"):
            return (99, k)
        nums = []
        for p in head.split():
            p = p.strip()
            if p[0].isdigit():
                nums = [int(x) for x in p.replace(".", " ").split() if x.isdigit()]
        return tuple(nums) if nums else (50, k)
    except Exception:
        return (50, k)


def write_outputs(snaps: list[BuildSnapshot]) -> None:
    keys = _all_keys(snaps)
    models = [s.model for s in snaps]
    by_model = {s.model: s.cells for s in snaps}

    rows = []
    for k in keys:
        row = {"section_subsection": k}
        for m in models:
            c = by_model[m].get(k, PopCell())
            row[f"{m}_status"] = c.status
            row[f"{m}_chars"] = c.chars
            row[f"{m}_source"] = c.source
            row[f"{m}_preview"] = c.preview
        previews = [row.get(f"{m}_preview", "") for m in models]
        row["identical"] = len(set(previews)) <= 1 and previews[0] == previews[-1]
        rows.append(row)

    # Markdown table (compact)
    md = [
        "# Consolidated CSR population — gemma4:31b vs gpt-oss:20b",
        "",
        "COPD protocol + foreign SAP/TLF. Full build path (`build_csr_title_page` + synopsis + "
        "§4 abbr LLM + §10–§12 contexts + all TLF summaries).",
        "",
        f"- gemma4:31b: §1 LLM={snaps[0].tp_llm_used}, {snaps[0].wall_sec}s, err={snaps[0].tp_error or '—'}",
        f"- gpt-oss:20b: §1 LLM={snaps[1].tp_llm_used}, {snaps[1].wall_sec}s, err={snaps[1].tp_error or '—'}",
        "",
        "### Placement gate (v3) — score before comparing models",
        "",
        "| Gate metric | gemma4:31b | gpt-oss:20b | Pass target |",
        "| --- | ---: | ---: | --- |",
    ]
    for label, key in (
        ("TLF package FOREIGN", "tlf_package_status", "FOREIGN expected"),
        ("TLF would block (advisory)", "tlf_gate_blocked", "N/A unless enforcing"),
        ("TLF tables summarized", "tlf_summarized", "allowed by default"),
        ("Summaries with 'supports Section'", "routing_leaks", "0"),
        ("Contexts with banned meta open", "meta_context_opens", "0"),
    ):
        md.append(
            f"| {label} | {snaps[0].extra.get(key, '—')} | {snaps[1].extra.get(key, '—')} | {key if 'FOREIGN' in str(key) else 'see Pass target'} |"
        )
    md += [
        "",
        "| Section / subsection / field | gemma4:31b status | chars | gpt-oss:20b status | chars | Same preview? |",
        "| --- | --- | ---: | --- | ---: | --- |",
    ]
    for r in rows:
        md.append(
            f"| {_esc(r['section_subsection'])} | {r[f'{models[0]}_status']} | {r[f'{models[0]}_chars']} | "
            f"{r[f'{models[1]}_status']} | {r[f'{models[1]}_chars']} | {'Yes' if r['identical'] else '**No**'} |"
        )

    md.append("")
    md.append("## Preview column (first 280 chars per model where different)")
    md.append("")
    for r in rows:
        if r["identical"]:
            continue
        md.append(f"### {_esc(r['section_subsection'])}")
        for m in models:
            md.append(f"**{m}** ({r[f'{m}_status']}, {r[f'{m}_chars']} chars):  ")
            md.append(f"> {r[f'{m}_preview']}")
        md.append("")

    detail = ["# Full text diff (rows where previews differ)", ""]
    for r in rows:
        if r["identical"]:
            continue
        detail.append(f"## {_esc(r['section_subsection'])}")
        for m in models:
            full = by_model[m].get(r["section_subsection"], PopCell()).full
            detail.append(f"### {m}")
            detail.append(full or "_(empty)_")
            detail.append("")

    (ROOT / "CSR_MODEL_CONSOLIDATED_TABLE.md").write_text("\n".join(md), encoding="utf-8")
    (ROOT / "CSR_MODEL_CONSOLIDATED_DETAILS.md").write_text("\n".join(detail), encoding="utf-8")
    (ROOT / "CSR_MODEL_CONSOLIDATED.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print("Wrote CSR_MODEL_CONSOLIDATED_TABLE.md (", len(rows), "rows)")


def _esc(s: str) -> str:
    return (s or "").replace("|", "\\|").replace("\n", " ")


def main() -> None:
    from pip_bridge import extract_pdf

    for p in PATHS.values():
        if not p.is_file():
            sys.exit(f"Missing: {p}")

    print("Extracting PDFs…")
    proto = extract_pdf(PATHS["protocol"].read_bytes(), PATHS["protocol"].name)
    sap = extract_pdf(PATHS["sap"].read_bytes(), PATHS["sap"].name)
    tlf = extract_pdf(PATHS["tlf"].read_bytes(), PATHS["tlf"].name)

    snaps = []
    for m in MODELS:
        print(f"\n========== {m} ==========")
        snaps.append(build_snapshot(m, proto, sap, tlf))
        print(f"Done in {snaps[-1].wall_sec}s — cells={len(snaps[-1].cells)}")

    write_outputs(snaps)


if __name__ == "__main__":
    main()
