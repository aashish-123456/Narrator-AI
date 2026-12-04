"""Audit every rulebook section: resolution, composition, render mapping, TLF tables."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOL))
sys.path.insert(0, str(ROOT))

import csr_engine
import tlf_structure


def _summarize_items(items: list) -> dict:
    kinds = Counter(i.kind for i in items)
    placeholders = [i.text[:120] for i in items if i.kind == "placeholder"]
    tables = sum(1 for i in items if i.kind == "table")
    words = sum(len((i.text or "").split()) for i in items if i.kind in ("para", "bullet", "summary"))
    return {
        "kinds": dict(kinds),
        "tables": tables,
        "words": words,
        "placeholders": placeholders,
        "empty": not items or all(i.kind == "placeholder" for i in items),
    }


def audit_build(*, label: str, protocol: Path, sap: Path | None, tlf: list[Path], llm: dict | None = None) -> dict:
    rb = TOOL / "csr_rulebook.json"
    prep = csr_engine.prepare(rb, protocol, sap_path=sap, tlf_paths=tlf)
    laid_out = tlf_structure.structure_tlfs(prep["tlfs"])
    tlf_struct = tlf_structure.overlay(laid_out, {})
    llm = llm or {}
    composed = csr_engine.compose(
        prep["rulebook"],
        prep["plan"],
        prep["docs"],
        prep["tlfs"],
        {},
        {k: v for k, v in llm.items() if not k.startswith("_")},
        llm.get("_arm_map", {}),
        tlf_struct,
        llm.get("_fields", {}).get("_product_terms", []),
    )
    # heading map without rendering
    import docx
    template = TOOL / "_disposable_template.docx"
    heads = {}
    if template.is_file():
        doc = docx.Document(str(template))
        heads = csr_engine.map_headings(doc, prep["rulebook"])

    sections = []
    for sec in prep["rulebook"]["sections"]:
        sid = sec["id"]
        plan = prep["plan"].get(sid, {})
        items = composed.get(sid, [])
        sm = _summarize_items(items)
        tlf_hits = [h for h in plan.get("hits", []) if h.get("doc") == "TLF"]
        miss_tlf = plan.get("missing_tlf_categories") or []
        issues = []
        if sid.startswith(tuple(str(i) for i in range(10))) and sid[0].isdigit():
            if sid not in heads:
                issues.append("not_mapped_to_template_heading")
        cls = sec["content_class"]
        if cls == "RESULTS" and sec.get("tlf_categories") and not sm["tables"] and not tlf_hits:
            issues.append("results_section_no_tlf_matched")
        if cls == "RESULTS" and miss_tlf and not sm["tables"]:
            issues.append(f"missing_tlf_categories:{','.join(miss_tlf)}")
        if sm["empty"] and sec.get("fallback"):
            issues.append("fallback_only")
        if sm["empty"] and cls not in ("INDEX", "ADMIN") and not sec["template_heading"].endswith("— no body"):
            if sec["id"] not in ("5", "7", "9", "9.4", "9.5", "11", "12", "14"):
                if not any("Parent heading" in sec.get("purpose", "") for _ in [0]):
                    if "Parent heading" not in (sec.get("purpose") or ""):
                        issues.append("no_content")
        sections.append(
            {
                "id": sid,
                "class": cls,
                "heading": sec["template_heading"],
                "mapped": sid in heads,
                "hits": len(plan.get("hits", [])),
                "tlf_hits": len(tlf_hits),
                "missing_tlf_categories": miss_tlf,
                **sm,
                "issues": issues,
            }
        )
    return {
        "label": label,
        "protocol_blocks": len(prep["docs"]["PROTOCOL"]),
        "sap_blocks": len(prep["docs"]["SAP"]),
        "tlf_blocks": len(prep["tlfs"]),
        "tlf_structured": len(tlf_struct),
        "sections_with_issues": sum(1 for s in sections if s["issues"]),
        "sections": sections,
    }


def main():
    cases = []
    coronary_proto = Path(r"C:\Users\aashish\Downloads\Protocols\coronary artery disease.pdf")
    coronary_tlf = Path(r"C:\Users\aashish\Downloads\Tables and figures.pdf")
    warts_sap = Path(r"C:\Users\aashish\Downloads\SAP_002(Common Warts).pdf")
    if coronary_proto.is_file():
        cases.append(
            ("coronary_mixed", coronary_proto, warts_sap if warts_sap.is_file() else None, [coronary_tlf] if coronary_tlf.is_file() else [])
        )
    med1_proto = TOOL / "studies" / "MED1-202201" / "production_path" / "protocol.pdf"
    med1_tlf = TOOL / "studies" / "MED1-202201" / "production_path" / "tlf_1.pdf"
    med1_llm = TOOL / "studies" / "MED1-202201" / "llm_outputs.json"
    if med1_proto.is_file() and med1_tlf.is_file():
        llm = json.loads(med1_llm.read_text(encoding="utf-8")) if med1_llm.is_file() else {}
        cases.append(("MED1-202201", med1_proto, None, [med1_tlf], llm))

    out_dir = TOOL / "studies" / "_section_audit"
    out_dir.mkdir(parents=True, exist_ok=True)
    reports = []
    for row in cases:
        label = row[0]
        llm = row[4] if len(row) > 4 else None
        rep = audit_build(label=label, protocol=row[1], sap=row[2], tlf=row[3], llm=llm)
        path = out_dir / f"{label}_sections.json"
        path.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
        reports.append(rep)
        bad = [s for s in rep["sections"] if s["issues"]]
        print(f"\n=== {label} ===")
        print(f"blocks P/S/T = {rep['protocol_blocks']}/{rep['sap_blocks']}/{rep['tlf_blocks']} structured={rep['tlf_structured']}")
        print(f"sections with issues: {rep['sections_with_issues']}/{len(rep['sections'])}")
        for s in bad[:25]:
            print(f"  {s['id']:8} {s['class']:10} hits={s['hits']} tbl={s['tables']} w={s['words']} -> {s['issues']}")
        if len(bad) > 25:
            print(f"  ... and {len(bad) - 25} more")
    return 0 if reports else 1


if __name__ == "__main__":
    raise SystemExit(main())
