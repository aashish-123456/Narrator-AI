"""Phase 38 table-summary association regression tests (no LLM/network)."""
from __future__ import annotations

import os

import csr_assembly
import csr_table_intelligence as tic


def test_footnote_plausible_rejects_analysis_set_bleed_on_treatment_error_table():
    md = "| Treatment error type | Document in AE eCRF |\n|---|---|\n| Misuse | Yes |"
    bleed = (
        "The Primary Efficacy Analysis Set (PEAS) consists of all randomized participants "
        "who had an attack treated with study drug in each of the 2 attack periods."
    )
    assert not csr_assembly._footnote_plausible_for_table(md, "Table 7:", bleed)


def test_tbl_001_degenerate_grid_skips_fabricated_lab_summary():
    md = "| col1 | col2 | col3 | col4 | col5 | col6 |\n| --- | --- | --- | --- | --- | --- |\n"
    assert csr_assembly._grid_is_degenerate(md)
    tier = csr_assembly.summary_quality_tier(
        "The table below presents the demographic and baseline characteristics of the N=134 "
        "randomised participants, summarising age, sex, and disease history across the two "
        "treatment arms, with 68% of participants in arm A and a median age of 38 years "
        "(range 18-75); the groups were well balanced at baseline with no notable differences.",
        table_md="| a | b |\n| 1 | 2 |",
    )
    assert tier["tier"] in ("good", "strong")

    got = csr_assembly.summarize_table(
        "Schedule of Assessments",
        md,
        tlf_package_status="verified",
    )
    assert got in ("", tic.SUMMARY_INCOMPLETE)


def test_tbl_002_objectives_family_not_classified_as_laboratory():
    md = (
        "| Objective | Endpoint |\n| --- | --- |\n"
        "| Primary | Change from baseline in attack rate |\n"
    )
    fam = tic.classify_table_family("Study objectives and endpoints", md)
    assert fam == tic.TableFamily.OBJECTIVES_ENDPOINTS
    assert not tic.summary_contradicts_family(
        "The table lists primary and secondary efficacy endpoints.",
        fam,
    )
    bad = (
        "Haemoglobin, creatinine, ALT, and glucose laboratory parameters are summarized "
        "with no data rows."
    )
    assert tic.summary_contradicts_family(bad, fam)


def test_tbl_003_ethics_summary_rejects_lab_narrative():
    md = (
        "| Ethics committee | Country | Approval date |\n| --- | --- | --- |\n"
        "| Central IRB | US | 01 Jan 2024 |\n"
    )
    fam = tic.classify_table_family("Study administrative governance", md)
    assert fam in (
        tic.TableFamily.ETHICS_APPROVAL,
        tic.TableFamily.ADMINISTRATIVE,
    )
    assert tic.summary_contradicts_family(
        "Laboratory parameters include haemoglobin, white blood cells, and creatinine.",
        fam,
    )


def test_soa_unfaithful_markdown_rejected():
    md = (
        "| X | X | X |\n| --- | --- | --- |\n"
        "| X | Xⁱⁱ |  |\n| X |  | X |\n"
    )
    assert not csr_assembly._soa_markdown_faithful(md)


def test_soa_fragment_detected_for_drop():
    from csr_assembly import CSRItem

    it = CSRItem(
        "tlf_69_1",
        "tlf",
        "9.5",
        "Efficacy and Safety Variables",
        "Table",
        "|  | col2 X | col3 X |\n| --- | --- | --- |\n",
        footnote="ePRO: Electronic daily HAE diary Screening Phase Day -28",
    )
    assert csr_assembly.is_soa_layout_fragment(it)
    assert not csr_assembly.table_needs_vision_recovery(it)


def test_toc_stub_triggers_vision_recovery():
    md = "| Table 6: List of Safety Laboratory Tests .............. 59 |\n|---|\n| |\n"
    assert csr_assembly._markdown_is_toc_stub(md)
    assert csr_assembly._grid_is_degenerate(md)


def test_dedicated_repair_vision_defaults_to_nvidia(monkeypatch):
    import pip_bridge

    monkeypatch.delenv("CSR_VISION_REPAIR_PROVIDER", raising=False)
    assert pip_bridge.use_dedicated_repair_vision()
    monkeypatch.setenv("CSR_VISION_REPAIR_PROVIDER", "same")
    assert not pip_bridge.use_dedicated_repair_vision()


def test_healthy_table_skips_vision_recovery():
    from csr_assembly import CSRItem

    md = "| IRB | Approval |\n| --- | --- |\n| WIRB | Yes |\n"
    it = CSRItem("tlf_10_0", "tlf", "9.5", "x", "Ethics", md)
    assert not csr_assembly.table_needs_vision_recovery(it)


def test_tbl_007_borderless_x_marker_not_true_empty():
    md = (
        "| Assessment | V1 | V2 | V3 |\n| --- | --- | --- | --- |\n"
        "| Physical exam | X | X |  |\n| PK sample |  | X | X |\n"
    )
    assert not csr_assembly._grid_is_degenerate(md)


def test_tbl_008_contradictory_summary_marked_incomplete():
    ethics_md = "| IRB | Approval |\n| --- | --- |\n| WIRB | Yes |\n"
    fam = tic.classify_table_family("Ethics approvals", ethics_md)
    bogus = (
        "Neutrophils, platelets, haemoglobin, and glucose values are reported across arms."
    )
    assert tic.summary_contradicts_family(bogus, fam)


def test_tbl_009_site_listing_not_classified_as_ethics():
    md = (
        "| PI | Co-investigator | Hospital | Country | Enrolled |\n| --- | --- | --- | --- | --- |\n"
        "| A Name | B Name | CHU de Lille | France | 0 |\n"
    )
    fam = tic.classify_table_family("Table of investigators", md)
    assert fam == tic.TableFamily.INVESTIGATOR_SITE


def test_tbl_010_degenerate_x_grid_summary_suppressed():
    blob = (
        "The table marks entries using X across four rows and five columns, with parenthetical "
        "footnote references such as col2 X col3 X."
    )
    assert tic.summary_is_degenerate_grid_narrative(blob)


# ---------------------------------------------------------------- Phase 38 population / attacks
def test_pop_peas_detected_and_not_called_other_set():
    md = (
        "| Endpoint | Deucrictibant | Placebo |\n| --- | --- | --- |\n"
        "| Time to onset | 1.1 h | 3.2 h |\n"
    )
    pop = tic.detect_analysis_population(
        "Primary efficacy endpoint (Primary Efficacy Analysis Set)", md)
    assert pop == tic.AnalysisPopulation.PEAS
    # A summary that calls a PEAS result a 'safety analysis set' result is a contradiction.
    assert tic.summary_misstates_population(
        "In the safety analysis set, time to onset favoured deucrictibant.", pop)
    # A summary that correctly names PEAS (or is population-silent) is fine.
    assert not tic.summary_misstates_population(
        "In the primary efficacy analysis set, onset was faster with deucrictibant.", pop)
    assert not tic.summary_misstates_population("Onset of relief was faster with deucrictibant.", pop)


def test_pop_safety_set_detected():
    md = "| AE | n | % |\n| --- | --- | --- |\n| Headache | 3 | 10 |\n"
    assert tic.detect_analysis_population("TEAEs (Safety Analysis Set)", md) == tic.AnalysisPopulation.SAFETY


def test_unknown_population_never_flags():
    assert tic.detect_analysis_population("Table 5 results", "| a | b |\n| - | - |\n| 1 | 2 |\n") == \
        tic.AnalysisPopulation.UNKNOWN
    assert not tic.summary_misstates_population(
        "The safety analysis set showed few events.", tic.AnalysisPopulation.UNKNOWN)


def test_unit_treated_attacks_vs_participants():
    attacks_md = (
        "| Attacks treated | One capsule | Two capsules |\n| --- | --- | --- |\n"
        "| HAE attacks | 120 | 35 |\n"
    )
    assert tic.detect_count_unit("Attacks treated with one or two capsules", attacks_md) == \
        tic.CountUnit.TREATED_ATTACKS
    part_md = "| Participants | n |\n| --- | --- |\n| Randomized | 61 |\n"
    assert tic.detect_count_unit("Disposition of participants", part_md) == tic.CountUnit.PARTICIPANTS


def test_population_clause_mentions_attacks_and_set():
    clause = tic.population_prompt_clause(tic.AnalysisPopulation.PEAS, tic.CountUnit.TREATED_ATTACKS)
    assert "PEAS" in clause and "TREATED ATTACKS" in clause
    assert tic.population_prompt_clause(tic.AnalysisPopulation.UNKNOWN, tic.CountUnit.UNKNOWN) == ""


def test_build_contract_stable_id_and_fields():
    md = "| Endpoint | Value |\n| --- | --- |\n| Onset | 1.1 |\n"
    c1 = tic.build_contract("Primary endpoint (PEAS)", md, source_component_id="TLF", page=42)
    c2 = tic.build_contract("Primary endpoint (PEAS)", md, source_component_id="TLF", page=42)
    assert c1.table_id == c2.table_id and c1.table_id.startswith("tbl:")
    assert c1.population == tic.AnalysisPopulation.PEAS
    assert c1.family == tic.TableFamily.EFFICACY_RESULTS
    # A different source component yields a different identity (association key).
    assert tic.build_contract("Primary endpoint (PEAS)", md, source_component_id="PROTO").table_id != c1.table_id


# ---------------------------------------------------------------- SAP vs amendment version
def test_sap_version_mismatch_flagged():
    import csr_version_reconcile as vr
    proto = "Clinical Study Protocol\nProtocol Amendment 4.1\n17 January 2025\nPHA022121-C306"
    sap = ("Statistical Analysis Plan\nThis SAP is based on Protocol Amendment 4 dated 15 January 2025.")
    r = vr.reconcile(proto, sap)
    assert r.protocol_amendment == "4.1"
    assert r.sap_declared_amendment == "4"
    assert r.verdict == "MISMATCH"
    assert "do not assume" in r.note.lower()


def test_sap_version_match():
    import csr_version_reconcile as vr
    proto = "Protocol Amendment 4 dated 15 January 2025"
    sap = "This SAP is based on Protocol Amendment 4."
    r = vr.reconcile(proto, sap)
    assert r.verdict == "MATCH"


def test_collect_abbreviations_from_grid_teae():
    from types import SimpleNamespace
    from pip_bridge import RegionView

    grid = {
        "headers": ["Abbreviation", "Definition"],
        "rows": [
            ["TEAE", "Treatment-emergent adverse event"],
            ["SAE", "Serious adverse event"],
        ],
    }
    reg = RegionView(
        id="t1",
        page=1,
        category="table",
        kind="table",
        status="ok",
        bbox=[0, 0, 1, 1],
        confidence=1.0,
        agent="test",
        escalated=False,
        notes=None,
        text="List of Abbreviations and Definition of Terms",
        table_grid=grid,
    )
    er = SimpleNamespace(pages=[SimpleNamespace(regions=[reg])])
    got = csr_assembly._collect_abbreviations_from_grids([er])
    assert got.get("TEAE", "").startswith("Treatment-emergent")


def test_tbl_010_keep_table_symbols_by_default():
    os.environ.pop("CSR_STRIP_TABLE_SYMBOLS", None)
    assert csr_assembly._keep_table_cell_symbols()
    os.environ["CSR_STRIP_TABLE_SYMBOLS"] = "1"
    assert not csr_assembly._keep_table_cell_symbols()
    assert csr_assembly._strip_label_marker("Other*") == "Other"
    os.environ.pop("CSR_STRIP_TABLE_SYMBOLS", None)


def test_tbl_011_table_facts_include_symbols_and_footnote():
    md = "| Arm | n |\n| --- | --- |\n| Placebo | 42* |\n"
    fn = "* Includes imputed attacks"
    facts = csr_assembly._table_facts(md, fn)
    assert "symbol" in facts.lower()
    assert "42" in facts
    assert "imputed" in facts.lower()


def test_tbl_012_split_md_table_footnote():
    block = "| A | B |\n| --- | --- |\n| 1 | 2 |\n\n* Footnote line"
    grid, foot = csr_assembly._split_md_table_footnote(block)
    assert "| 1 |" in grid
    assert "Footnote" in foot