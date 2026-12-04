"""Phase 38 — §11 S-table wiring regression tests (no LLM/network).

Verifies that csr_section11.tlf_home_subsection now places each appendix S-table into the CORRECT §11
leaf (this tool numbers §11.4 = study duration, §11.5 = efficacy results), instead of the old
behaviour that dumped every 'Table S<n>' into §11.5 and even leaked §10/§12 S-tables into §11.
"""
from __future__ import annotations

import csr_section11 as s11


class _Item:
    def __init__(self, name="", markdown="", footnote=""):
        self.name = name
        self.markdown = markdown
        self.footnote = footnote


# Real RAPIDe-3 appendix captions carried as the table NAME (as the composite labels them).
CAPS = {
    "S1": "Table S1: Primary and secondary efficacy endpoints and definitions",
    "S2": "Table S2: Participant location by country (all randomised participants)",
    "S3": "Table S3: Demographics and characteristics of participants at baseline (primary efficacy analysis set)",
    "S4": "Table S4: Important protocol deviations (all randomised participants)",
    "S5": "Table S5: Characteristics of attacks treated with study drug (primary efficacy analysis set)",
    "S6": "Table S6: Attacks treated with one or two capsules of study drug and rescue medication (primary efficacy analysis set)",
    "S7": "Table S7: Secondary efficacy endpoints as measured using AMRA (primary efficacy analysis set)",
    "S8": "Table S8. Sensitivity analyses for the primary and secondary endpoints in all participants with at least one treated attack",
    "S9": "Table S9: Supplemental analyses for the primary endpoint",
    "S10": "Table S10. Efficacy outcomes for participants with hereditary angioedema with normal C1 inhibitor",
    "S11": "Table S11: Adverse events within 3 days of study drug administration (safety analysis set)",
}

# Expected §11 leaf (this tool's numbering). None => the S-table does NOT belong in §11
# (it is placed by the §10 or §12 router, or is a definition table).
EXPECT_S11 = {
    "S1": None,    # endpoint DEFINITIONS, not a §11 result
    "S2": None,    # §10 disposition context / §14 — not a §11 efficacy result
    "S3": "11.2",  # PEAS baseline
    "S4": None,    # §10.2 protocol deviations — must NOT leak into §11
    "S5": "11.2",  # attack baseline characteristics
    "S6": "11.3",  # capsule/rescue compliance
    "S7": "11.5",  # AMRA secondary efficacy (router "11.4" -> tool efficacy leaf "11.5")
    "S8": "11.5",  # SEAS sensitivity analyses
    "S9": "11.5",  # supplemental primary-endpoint analyses
    "S10": "11.5", # nC1-INH efficacy subgroup
    "S11": None,   # §12.2 adverse events — must NOT leak into §11
}


def test_each_s_table_lands_in_expected_s11_leaf():
    for sid, cap in CAPS.items():
        got = s11.tlf_home_subsection(_Item(name=cap))
        assert got == EXPECT_S11[sid], f"{sid}: got {got!r}, want {EXPECT_S11[sid]!r}"


def test_s4_deviations_no_longer_leak_into_s11():
    # Regression: the old generic 'Table S\\d+' fallback put S4 into §11.5. It must now be excluded.
    assert s11.tlf_home_subsection(_Item(name=CAPS["S4"])) is None


def test_efficacy_s_tables_go_to_results_leaf_not_duration():
    # 11.4 is study duration in this tool; efficacy S-tables must land in 11.5, never 11.4.
    for sid in ("S7", "S8", "S9", "S10"):
        assert s11.tlf_home_subsection(_Item(name=CAPS[sid])) == "11.5"


def test_non_s_table_still_uses_generic_routing():
    # A normal sponsor TLF (numbered 14.x, not 'Table S<n>') is untouched by the S-table override.
    demo = _Item(name="Table 14.1.2 Demographic and Baseline Characteristics")
    assert s11.tlf_home_subsection(demo) == "11.2"
