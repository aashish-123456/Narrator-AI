"""Rulebook Build CSR path. Does not set POPULATED."""
from __future__ import annotations

import inspect
import json
from pathlib import Path

import csr_rulebook_build as build
import csr_engine

ROOT = Path(__file__).resolve().parent


def test_fill_template_is_not_the_rulebook_entry():
    assert hasattr(build, "build_rulebook_csr")
    assert "fill_template" not in inspect.getsource(build.build_rulebook_csr)


def test_qc_approval_never_sets_populated():
    failed = build.qc_approval({"QC1": 2, "QC6": 1})
    assert failed["automatic_qc_approval"] is False
    assert failed["qc_status"] == "QC_FAILED"
    assert failed["populated"] is False
    assert failed["accepted_for_population"] is False

    gaps = build.qc_approval({"QC6": 66})
    assert gaps["automatic_qc_approval"] is True
    assert gaps["qc_status"] == "QC_PASSED_WITH_GAPS"
    assert gaps["populated"] is False
    assert gaps["accepted_for_population"] is False

    clean = build.qc_approval({})
    assert clean["automatic_qc_approval"] is True
    assert clean["qc_status"] == "QC_PASSED"
    assert clean["populated"] is False


def test_merge_manual_fill_only_when_empty():
    llm = {"12.4": [{"placeholder": "[DATA REQUIRED — deaths listing]"}]}
    out = csr_engine.merge_manual_fill(llm, {"12.4": "No deaths were reported."})
    assert out["12.4"] == ["No deaths were reported."]
    kept = csr_engine.merge_manual_fill(
        {"9.1": ["The study was a randomised, open-label trial."]},
        {"9.1": "override"},
    )
    assert kept["9.1"] == ["The study was a randomised, open-label trial."]


def test_med1_detected_from_text():
    fake = b"%PDF-1.4\nMED1-202201 CADLY II protocol"
    assert build.detect_study_id(fake, "Oncology Study protocol..pdf") == "MED1-202201"
    assert build.detect_study_id(b"%PDF-1.4 other study", "x.pdf") == ""


def test_med1_pack_present():
    pack = build.med1_pack()
    assert pack["used_worked_example"] is True
    assert pack["llm"]
    assert pack["tlf_structured"]


def test_engine_run_does_not_set_populated_keys():
    src = inspect.getsource(csr_engine.run_engine)
    assert '"populated": False' in src
    assert '"accepted_for_population": False' in src


def test_intro_marker_does_not_match_every_paragraph():
    import re

    parts = [r"pilot", r"this (study|trial)", r"we (have|now)"]
    marker = re.compile(r"\b(" + "|".join(parts) + r")\b", re.I)
    assert not marker.search("Coronary artery disease is common.")
    proto = Path(r"C:\Users\aashish\Downloads\Protocols\coronary artery disease.pdf")
    if not proto.is_file():
        return
    prep = csr_engine.prepare(ROOT / "csr_tool" / "csr_rulebook.json", proto)
    pull = next(s for s in prep["rulebook"]["sections"] if s["id"] == "7.1")["sources"][0]
    bg, ra = csr_engine.intro_paragraphs(prep["docs"], pull, [])
    assert len(bg) >= 5, "7.1 should receive disease-background paragraphs, not an empty split"
    assert len(ra) >= 3, "7.2 should receive device/rationale paragraphs from later intro sections"


def test_elca_inclusion_subsection_extracted():
    proto = Path(r"C:\Users\aashish\Downloads\Protocols\coronary artery disease.pdf")
    if not proto.is_file():
        return
    prep = csr_engine.prepare(ROOT / "csr_tool" / "csr_rulebook.json", proto)
    composed = csr_engine.compose(
        prep["rulebook"], prep["plan"], prep["docs"], prep["tlfs"], {}, {}, {}, {}, {},
    )
    items = composed.get("9.3.1") or []
    text = " ".join(i.text for i in items if i.text)
    assert "18 years" in text or "inclusion" in text.lower()


def test_protocol_personnel_parsed_for_section6_table():
    proto = Path(r"C:\Users\aashish\Downloads\Protocols\coronary artery disease.pdf")
    if not proto.is_file():
        return
    import csr_rulebook_metadata as meta
    prep = csr_engine.prepare(ROOT / "csr_tool" / "csr_rulebook.json", proto)
    fields = meta.merge_admin_fields({}, prep["docs"], prep["synopsis_fields"], {})
    personnel = fields.get("personnel") or []
    assert len(personnel) >= 2
    roles = " ".join(r for r, _ in personnel).lower()
    assert "sponsor" in roles or "clinical research" in roles


def test_conduct_metadata_fills_regulatory_section():
    import csr_rulebook_metadata as meta
    md = meta.normalize_metadata({"registry_nct": "NCT12345678", "regulatory_summary": "FDA PMA 1993"})
    items = meta.conduct_compose_items(
        {"extract": "exact_value", "note": "regulatory_approvals[]"},
        md,
        "5.4",
    )
    blob = " ".join(i.text for i in items)
    assert "NCT12345678" in blob and "FDA" in blob


def test_section_14_plan_includes_all_tlfs():
    rb = json.loads((ROOT / "csr_tool" / "csr_rulebook.json").read_text(encoding="utf-8"))
    tlfs = [
        csr_engine.TLF("Table 1", "Demographics", 1, ["a  b"], "DEMOGRAPHICS_BASELINE"),
        csr_engine.TLF("Table 2", "Unclassified title", 2, ["x  y"], "UNCLASSIFIED"),
    ]
    plan = csr_engine.resolve(rb, {"PROTOCOL": [], "SAP": []}, tlfs, {})
    hits = plan["14"]["hits"]
    assert len(hits) == 2
    assert {h["ref"] for h in hits} == {"Table 1", "Table 2"}


def test_segment_rejects_schedule_electrocardiogram():
    lines = [
        "  2. LIST OF PARTICIPATING INVESTIGATORS",
        "  Dr Smith",
        "3.   Electrocardiogram",
        "  9. BACKGROUND AND INTRODUCTION",
        "  Coronary artery disease is common.",
    ]
    blocks = csr_engine.segment("PROTOCOL", [lines])
    titles = [b.title for b in blocks]
    assert "Electrocardiogram" not in titles
    assert any("BACKGROUND" in t for t in titles)


def test_clean_source_text_strips_page_headers():
    raw = "CONFIDENTIAL Page 10 of 16 Aclaris\nReal content here.\nReal content here."
    out = csr_engine.clean_source_text(raw)
    assert "Page 10" not in out
    assert "Real content here." in out


def test_compose_empty_tlf_struct_rows_falls_back():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parent / "csr_tool"
    rb = json.loads((root / "csr_rulebook.json").read_text(encoding="utf-8"))
    llm = {"14": [{"tlf": "Supplementary table 2", "number": "Table 14.2", "summary": "-"}]}
    tlfs = [csr_engine.TLF("Supplementary table 2", "ADR by arm", 1, ["Arm A  10", "Arm B  12"])]
    plan = {"14": {"hits": []}}
    out = csr_engine.compose(rb, plan, {"PROTOCOL": [], "SAP": []}, tlfs, {}, llm, {}, {"Supplementary table 2": {"title": "x", "rows": []}}, [])
    assert out["14"]
    assert any(i.kind == "table" for i in out["14"])


def _main():
    tests = [
        test_fill_template_is_not_the_rulebook_entry,
        test_qc_approval_never_sets_populated,
        test_merge_manual_fill_only_when_empty,
        test_med1_detected_from_text,
        test_med1_pack_present,
        test_engine_run_does_not_set_populated_keys,
        test_intro_marker_does_not_match_every_paragraph,
        test_elca_inclusion_subsection_extracted,
        test_protocol_personnel_parsed_for_section6_table,
        test_conduct_metadata_fills_regulatory_section,
        test_section_14_plan_includes_all_tlfs,
        test_segment_rejects_schedule_electrocardiogram,
        test_clean_source_text_strips_page_headers,
        test_compose_empty_tlf_struct_rows_falls_back,
    ]
    failed = 0
    for fn in tests:
        try:
            fn()
            print(f"PASS {fn.__name__}")
        except Exception as exc:
            failed += 1
            print(f"FAIL {fn.__name__}: {type(exc).__name__}: {exc}")
    print(f"{len(tests) - failed}/{len(tests)} passed")
    raise SystemExit(failed)


if __name__ == "__main__":
    _main()
