"""CSR population system prompts load from disk."""
from __future__ import annotations


def test_sections_4_14_prompt_contains_gating_test():
    from csr_population_engine_prompt import CSR_SECTIONS_4_14_POPULATION_ENGINE_PROMPT

    p = CSR_SECTIONS_4_14_POPULATION_ENGINE_PROMPT
    assert "DYNAMIC CSR POPULATION" in p and "v3" in p
    assert "Placement Gate" in p
    assert "G4. Gating" in p
    assert "PART IV — SELF-AUDIT" in p
    assert "criterion atomicity" in p.lower()
    assert "Section 14 — implementation" in p


def test_tlf_routing_prompt_contains_routing_map():
    from csr_population_engine_prompt import CSR_TLF_SUMMARY_AND_ROUTING_PROMPT

    assert "TLF → HOME-SUBSECTION ROUTING MAP" in CSR_TLF_SUMMARY_AND_ROUTING_PROMPT
    assert "11.5.1" in CSR_TLF_SUMMARY_AND_ROUTING_PROMPT


def test_section_repair_prompt_loads():
    from csr_population_engine_prompt import CSR_SECTION_REPAIR_PROMPT

    assert "CSR Section Fixes" in CSR_SECTION_REPAIR_PROMPT
    assert "GLOBAL CHECKS" in CSR_SECTION_REPAIR_PROMPT
    assert "9.3.1 INCLUSION CRITERIA" in CSR_SECTION_REPAIR_PROMPT


def test_inline_placement_v4_1_loads():
    from csr_population_engine_prompt import CSR_INLINE_TABLE_FIGURE_PLACEMENT_PROMPT_V4_1

    assert "INLINE TABLE & FIGURE PLACEMENT (v4.1)" in CSR_INLINE_TABLE_FIGURE_PLACEMENT_PROMPT_V4_1
    assert "Stage B — Study fingerprint" in CSR_INLINE_TABLE_FIGURE_PLACEMENT_PROMPT_V4_1
    assert "inline_full" in CSR_INLINE_TABLE_FIGURE_PLACEMENT_PROMPT_V4_1


def test_full_stack_includes_all_three():
    from csr_population_engine_prompt import (
        FULL_CSR_POPULATION_SYSTEM_PROMPT,
        GENERIC_CSR_POPULATION_ENGINE_PROMPT,
    )

    assert GENERIC_CSR_POPULATION_ENGINE_PROMPT[:80] in FULL_CSR_POPULATION_SYSTEM_PROMPT
    assert "NEGATIVE EXAMPLES" in FULL_CSR_POPULATION_SYSTEM_PROMPT
    assert "Purpose → Relation" in FULL_CSR_POPULATION_SYSTEM_PROMPT
    assert "INLINE TABLE & FIGURE PLACEMENT (v4.1)" in FULL_CSR_POPULATION_SYSTEM_PROMPT
