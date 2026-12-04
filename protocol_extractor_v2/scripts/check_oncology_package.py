"""One-off: oncology protocol + tables same-study check."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import csr_assembly
import csr_subsection_tlf_coverage as cov
import csr_tlf_placement_gate as tg
import doc_identifier as di
import pip_bridge
import study_package_gate as spg
from csr_sections_llm_population import classify_package_step0

PROTO = Path(
    r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology Study protocol..pdf"
)
TLF = Path(
    r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf"
)


def main() -> None:
    print("Extracting protocol (combined Protocol+SAP)...")
    proto = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name)
    print("Extracting TLF...")
    tlf = pip_bridge.extract_pdf(TLF.read_bytes(), TLF.name)

    docs = [
        {"kind": "protocol", "name": PROTO.name, "result": proto},
        {"kind": "tlf", "name": TLF.name, "result": tlf},
    ]
    ass = spg.assess_package(docs, required_types=("sap", "tlf"))
    ok, reason = ass.can_generate()
    canon = {k: v for k, v in (ass.canonical or {}).items() if not str(k).startswith("_")}

    print("\n=== PACKAGE ASSESSMENT ===")
    print("package_status:", ass.package_status)
    print("can_generate:", ok, reason or "")
    print("present_types:", sorted(ass.present_types))
    print("canonical:", json.dumps(canon, indent=2))

    print("\n=== LOGICAL SOURCES (embedded SAP) ===")
    for s in ass.logical_sources:
        print(json.dumps(s.row(), indent=2))

    print("\n=== PER-DOCUMENT IDENTITY ===")
    for d in ass.documents:
        print(json.dumps(d.row(), indent=2))

    if ass.quarantine:
        print("\n=== QUARANTINE ===")
        for q in ass.quarantine:
            print(json.dumps(q, indent=2))

    for label, path in [("protocol", PROTO), ("tlf", TLF)]:
        dc = di.classify_bytes(path.read_bytes(), use_llm=False)
        print(f"\n=== DOC IDENTIFIER ({label}) ===")
        print("predicted:", dc.label, "confidence:", dc.confidence)
        sub = dc.substantive or {}
        print("substantive:", {k: sub.get(k) for k in ("protocol", "sap", "tlf")})
        dist = dc.distribution or {}
        print(
            "distribution:",
            {k: dist.get(k) for k in ("sap_frac", "sap_plan_frac", "tlf_frac", "protocol_frac")},
        )

    canon_fp = spg.canonical_fingerprint(proto)
    tlf_st = spg.classify_document(
        canon_fp, tlf, source_type="TLF", document_id="tlf0", filename=TLF.name
    )
    items = csr_assembly.tlf_items(tlf) or csr_assembly.extract_sn_tables(tlf) or []
    items, _ = csr_assembly.dedupe_tlf_items(items)

    print("\n=== TLF DOC IDENTITY ===")
    print("identity_status:", tlf_st.identity_status)
    print("matched_fields:", tlf_st.matched_fields)
    print("mismatched_fields:", tlf_st.mismatched_fields)
    print("study_id_candidates:", tlf_st.study_id_candidates[:8])
    print("identity_reasons:", tlf_st.identity_reasons)
    print("TLF table count:", len(items))

    blocked = allowed = 0
    for it in items:
        g = tg.assess_tlf_table(
            canon_fp, it.name, it.markdown, package_doc_status=tlf_st.identity_status
        )
        if g.would_block:
            blocked += 1
        if g.allowed:
            allowed += 1
    print(
        f"TLF placement gate: would_block_if_enforced={blocked} "
        f"allowed_summarize={allowed} total={len(items)}"
    )

    sample_secs = [
        "10.1",
        "10.2",
        "11.2",
        "11.5",
        "12.1",
        "12.2.2",
        "12.3",
        "12.5",
    ]
    coverage = cov.build_subsection_tlf_coverage(items, section_ids=sample_secs)
    print("\n=== TLF SUBSECTION COVERAGE (sample) ===")
    for sec in sorted(coverage):
        r = coverage[sec]
        print(
            f"{sec}: status={r.status} n={len(r.matched_titles)} "
            f"sample={r.matched_titles[:4]}"
        )

    placed = sum(1 for r in cov.build_subsection_tlf_coverage(items).values() if r.status == "placed")
    pending = sum(
        1
        for r in cov.build_subsection_tlf_coverage(items).values()
        if r.status == "pending" and r.expects_observed_tlf
    )
    print(f"\nFull coverage: placed={placed} pending_g4={pending}")

    st = classify_package_step0(docs, diagnostic_mode=False)
    print("\n=== STEP 0 (LLM population) ===")
    print(st.to_prompt_block())


if __name__ == "__main__":
    main()
