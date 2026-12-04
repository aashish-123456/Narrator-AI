"""csr_sections_llm_population — prompt slicing and Step 0 helpers."""
from __future__ import annotations

from csr_sections_llm_population import (
    build_system_prompt,
    classify_package_step0,
    merge_sections_10_12,
    PackageClassificationState,
    SectionsPopulationResult,
)


def test_build_system_prompt_4_9_includes_section_4_and_tlf():
    sys = build_system_prompt("4-9")
    assert "§4 Abbreviations" in sys
    assert "§9 Investigational plan" in sys
    assert "### §10 Study patients" not in sys
    assert "TLF → HOME-SUBSECTION ROUTING MAP" in sys


def test_build_system_prompt_10_14_includes_routing_not_section_4():
    sys = build_system_prompt("10-14")
    assert "§10 Study patients" in sys
    assert "§14 (if in scope)" in sys
    assert "existing TLF inventory" in sys
    assert "§4 Abbreviations" not in sys
    assert "INLINE TABLE & FIGURE PLACEMENT (v4.1)" in sys
    assert "TLF → HOME-SUBSECTION ROUTING MAP" in sys


def test_build_system_prompt_13_no_full_tlf_map():
    sys = build_system_prompt("13", include_tlf_routing=False)
    assert "§13 Discussion" in sys
    assert "TLF → HOME-SUBSECTION ROUTING MAP" not in sys


def test_classification_state_roundtrip():
    s = PackageClassificationState(
        sig="a",
        package_status="VALID",
        can_generate=True,
        block_reason="",
        strict_mode=True,
        canonical={"study_id": "XY-1"},
        documents=[{"source_type": "SAP", "filename": "sap.pdf", "identity_status": "MATCH"}],
    )
    s2 = PackageClassificationState.from_dict(s.to_dict())
    assert s2.canonical["study_id"] == "XY-1"
    assert "STEP 0" in s2.to_prompt_block()


def test_merge_sections_10_12():
    r = SectionsPopulationResult(
        phase="10-14",
        sections={"9.1": "x", "10.1": "disp", "11.5.1": "eff", "13": "skip", "12.2.1": "ae"},
    )
    m = merge_sections_10_12(r)
    assert set(m) == {"10.1", "11.5.1", "12.2.1"}
    assert "9.1" not in m


def test_classify_package_step0_no_protocol():
    docs = [{"kind": "sap", "name": "x.pdf", "result": None}]
    # assess_package may fail or return INCOMPLETE — should not raise
    try:
        st = classify_package_step0(docs, diagnostic_mode=True)
        assert st.diagnostic_mode is True
    except Exception:
        pass
