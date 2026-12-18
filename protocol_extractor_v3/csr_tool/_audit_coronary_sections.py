"""Audit rulebook sections 5–8 and 9.7.1 for coronary + mixed SAP package."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "csr_tool"))

PROTO = Path(r"C:\Users\aashish\Downloads\Protocols\coronary artery disease.pdf")
if not PROTO.is_file():
    PROTO = ROOT / "oncology_phase36_6_acceptance" / "sources" / "coronary artery disease.pdf"
TLF = Path(r"C:\Users\aashish\Downloads\Tables and figures.pdf")
if not TLF.is_file():
    TLF = ROOT / "oncology_phase36_6_acceptance" / "sources" / "Tables and figures.pdf"
SAP = Path(r"C:\Users\aashish\Downloads\SAP_002(Common Warts).pdf")
RB = ROOT / "csr_tool" / "csr_rulebook.json"
OUT = ROOT / "csr_tool" / "studies" / "coronary_mixed" / "audit"


def _heading_audit(docx_path: Path, ids: list[str]) -> list[dict]:
    import docx
    from csr_engine import norm_head

    doc = docx.Document(str(docx_path))
    rb = json.loads(RB.read_text(encoding="utf-8"))
    want = {s["id"]: s["template_heading"] for s in rb["sections"] if s["id"] in ids}
    found = {}
    for p in doc.paragraphs:
        st = p.style.name or ""
        if not st.lower().startswith("heading") and not re.match(r"^\d+(\.\d+)+\s", p.text.strip()):
            continue
        t = p.text.strip()
        for sid, tmpl in want.items():
            if sid in found:
                continue
            bare = re.sub(r"^[\d\.]+\s*", "", t)
            if norm_head(t) == norm_head(tmpl) or norm_head(bare) == norm_head(re.sub(r"^[\d\.]+\s*", "", tmpl)):
                m = re.match(r"^([\d\.]+)\s", t)
                found[sid] = {
                    "id": sid,
                    "expected": tmpl,
                    "actual": t,
                    "number_shown": bool(m and m.group(1).replace(".", "").isdigit()),
                    "style": st,
                }
    return [found.get(i, {"id": i, "expected": want[i], "actual": None, "number_shown": False}) for i in ids]


def main() -> None:
    import csr_rulebook_build as build
    import csr_rulebook_llm as llm

    llm.draft_missing_sections = lambda *a, **k: {
        "available": False, "detail": "skipped", "drafted": [], "skipped": [],
        "llm": dict(k.get("llm") or (a[4] if len(a) > 4 else {})),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, path in [("protocol", PROTO), ("tlf", TLF), ("sap", SAP)]:
        if not path.is_file():
            raise SystemExit(f"Missing {name}: {path}")

    report = build.build_rulebook_csr(
        protocol_bytes=PROTO.read_bytes(),
        protocol_name=PROTO.name,
        tlf_docs=[{"bytes": TLF.read_bytes(), "name": TLF.name}],
        sap_bytes=SAP.read_bytes(),
        sap_name=SAP.name,
        out_dir=OUT,
        name="coronary_mixed_CSR",
    )
    plan = json.loads((OUT / "population_plan.json").read_text(encoding="utf-8"))
    seg = json.loads((OUT / "segmentation.json").read_text(encoding="utf-8"))
    trace_path = OUT / "coronary_mixed_CSR_trace.csv"
    trace_rows = trace_path.read_text(encoding="utf-8").strip().splitlines()[1:] if trace_path.is_file() else []

    focus = ["5", "5.1", "5.2", "5.3", "5.4", "6", "7", "7.1", "7.2", "8", "9.7.1"]
    section_report = []
    for sid in focus:
        hits = (plan.get(sid) or {}).get("hits") or []
        trace = [r for r in trace_rows if r.startswith(sid + ",")]
        section_report.append({
            "id": sid,
            "hits": hits,
            "trace_lines": len(trace),
            "protocol_blocks": [b for b in seg.get("PROTOCOL", []) if sid in str(b.get("num", ""))][:5],
        })

    headings = _heading_audit(Path(report["docx"]), focus)
    payload = {
        "study_id": report.get("study_id"),
        "used_worked_example": report.get("used_worked_example"),
        "protocol_blocks": report.get("protocol_blocks"),
        "sap_blocks": report.get("sap_blocks"),
        "tlf_blocks": report.get("tlf_blocks"),
        "qc_status": report.get("qc_status"),
        "package_note": "CAD protocol + Common Warts SAP is cross-study unless gate enforced.",
        "sections": section_report,
        "headings": headings,
    }
    out_json = OUT / "sections_5_8_971_audit.json"
    out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(payload, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
