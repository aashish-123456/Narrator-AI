"""csr_subsection_tlf_coverage — deterministic TLF ↔ subsection matching."""
from __future__ import annotations

from dataclasses import dataclass

from csr_subsection_tlf_coverage import (
    build_subsection_tlf_coverage,
    coverage_prompt_block,
    merge_tlf_by_section,
    tlf_names_by_section,
)


@dataclass
class _Tlf:
    name: str
    markdown: str = ""


def test_disposition_table_placed_for_10_1():
    items = [_Tlf("Table 10.1 Subject disposition", "Screened randomized completed discontinued")]
    cov = build_subsection_tlf_coverage(items, section_ids=["10.1"])
    row = cov["10.1"]
    assert row.status == "placed"
    assert row.matched_titles
    assert "10.1" in coverage_prompt_block(cov)


def test_foreign_efficacy_not_placed_for_10_1():
    items = [_Tlf("Table 5 Complete clearance of warts", "primary endpoint response rate p=0.04")]
    cov = build_subsection_tlf_coverage(items, section_ids=["10.1"])
    assert cov["10.1"].status == "pending"


def test_merge_tlf_by_section_prefers_later_unique():
    a = {"10.1": ["A"]}
    b = {"10.1": ["B"], "11.2": ["Demo"]}
    m = merge_tlf_by_section(a, b)
    assert m["10.1"] == ["A", "B"]
    assert m["11.2"] == ["Demo"]


def test_tlf_names_only_placed():
    from csr_subsection_tlf_coverage import SubsectionTlfCoverage

    cov = {
        "10.1": SubsectionTlfCoverage("10.1", "Disp", True, "", ["T1"], status="placed"),
        "10.2": SubsectionTlfCoverage("10.2", "Dev", True, "", [], status="pending"),
    }
    assert tlf_names_by_section(cov) == {"10.1": ["T1"]}
