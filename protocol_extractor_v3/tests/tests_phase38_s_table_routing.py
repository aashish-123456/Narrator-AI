"""Phase 38 S-table routing regression tests (no LLM/network).

Verified against the REAL RAPIDe-3 supplementary-appendix captions.
"""
from __future__ import annotations

import csr_s_table_router as sr
from csr_table_intelligence import AnalysisPopulation, CountUnit

# The actual appendix captions (from the composite source), verbatim enough to test matching.
REAL_CAPTIONS = {
    "S1": "Table S1: Primary and secondary efficacy endpoints and definitions",
    "S2": "Table S2: Participant location by country (all randomised participants)",
    "S3": "Table S3: Demographics and characteristics of participants at baseline (primary efficacy analysis set)",
    "S4": "Table S4: Important protocol deviations (all randomised participants)",
    "S5": "Table S5: Characteristics of attacks treated with study drug (primary efficacy analysis set and all participants with at least one treated attack)",
    "S6": "Table S6: Attacks treated with one or two capsules of study drug and with or without conventional on-demand treatment as rescue medication (primary efficacy analysis set)",
    "S7": "Table S7: Secondary efficacy endpoints as measured using AMRA (primary efficacy analysis set)",
    "S8": "Table S8. Sensitivity analyses for the primary and secondary endpoints in the set of all participants with at least one treated attack",
    "S9": "Table S9: Supplemental analyses for the primary endpoint",
    "S10": "Table S10. Efficacy outcomes for participants with hereditary angioedema with normal C1 inhibitor who treated one attack with deucrictibant",
    "S11": "Table S11: Adverse events within 3 days of study drug administration (safety analysis set)",
}

EXPECTED_DEST = {
    "S1": "9.5", "S2": "10.1", "S3": "11.2", "S4": "10.2", "S5": "11.2",
    "S6": "11.3", "S7": "11.4", "S8": "11.4", "S9": "11.4", "S10": "11.4", "S11": "12.2",
}


def test_all_real_captions_route_to_expected_subsection():
    for sid, cap in REAL_CAPTIONS.items():
        r = sr.classify_s_table("Table", cap)
        assert r is not None, f"{sid} did not match"
        assert r.s_id == sid
        assert r.destination == EXPECTED_DEST[sid], f"{sid} -> {r.destination}, want {EXPECTED_DEST[sid]}"


def test_attack_level_tables_tagged_treated_attacks():
    for sid in ("S5", "S6", "S7", "S8", "S9"):
        assert sr.S_TABLE_ROUTES[sid].count_unit == CountUnit.TREATED_ATTACKS


def test_participant_level_tables_tagged_participants():
    for sid in ("S2", "S3", "S4"):
        assert sr.S_TABLE_ROUTES[sid].count_unit == CountUnit.PARTICIPANTS


def test_populations_match_captions():
    assert sr.S_TABLE_ROUTES["S3"].population == AnalysisPopulation.PEAS
    assert sr.S_TABLE_ROUTES["S4"].population == AnalysisPopulation.RANDOMIZED
    assert sr.S_TABLE_ROUTES["S8"].population == AnalysisPopulation.SEAS
    assert sr.S_TABLE_ROUTES["S11"].population == AnalysisPopulation.SAFETY


def test_s1_is_definition_not_results():
    assert sr.S_TABLE_ROUTES["S1"].data_class == "DEFINITION"


def test_every_s_table_is_publication_provenance():
    for r in sr.S_TABLE_ROUTES.values():
        assert r.provenance == sr.SOURCE_PUBLICATION


def test_non_s_table_returns_none():
    assert sr.classify_s_table("Table 6", "Table 6: List of Safety Laboratory Tests") is None
    assert sr.classify_s_table("Ethics committees", "Table I: Ethics committees") is None


def test_population_mismatch_flags_changed_caption():
    # S3 recorded as PEAS; a caption that says "safety analysis set" is a contradiction.
    s3 = sr.S_TABLE_ROUTES["S3"]
    assert sr.population_mismatch(s3, "Demographics (safety analysis set)")
    assert not sr.population_mismatch(s3, REAL_CAPTIONS["S3"])


def test_contract_destination_populated_from_s_table():
    import csr_table_intelligence as tic
    c = tic.build_contract("Table", "| a | b |\n|-|-|\n| 1 | 2 |",
                           formal_caption=REAL_CAPTIONS["S4"], source_component_id="APPX")
    assert c.destination_section == "10.2"
