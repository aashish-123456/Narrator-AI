"""csr_tlf_render_v4 — v4.1 table/figure HTML order."""
from __future__ import annotations

from dataclasses import dataclass

import csr_tlf_render_v4 as v4


@dataclass
class _It:
    name: str
    markdown: str = "| A |\n|---|\n| 1 |"
    summary: str = "Summary line."
    footnote: str = ""
    formal_caption: str = ""
    section: str = "11.2"
    section_name: str = "Demographics"


def test_grid_header_is_not_used_as_caption():
    import csr_assembly as asm

    md = "| Parameter | Placebo | Drug |\n|---|---|---|\n| n | 10 | 12 |"
    assert not asm.is_valid_table_caption("Parameter | Placebo | Drug", md)
    it = _It(
        name="Parameter | Placebo | Drug",
        formal_caption="Parameter | Placebo | Drug",
        markdown=md,
    )
    assert v4.table_display_name(it) == "Table"


def test_real_table_number_caption_accepted():
    import csr_assembly as asm

    md = "| Parameter | Placebo |\n|---|---|\n| n | 10 |"
    assert asm.is_valid_table_caption("Table 14.2.1. Demographics", md)


def test_table_block_order_name_summary_grid_caption():
    # Summary is given in CSR voice ("The table below presents …") so the render-time
    # normalize_table_summary_opener pass is a no-op and the order check is stable.
    it = _It(name="Table S3. Baseline",
             summary="The table below presents the baseline characteristics of participants.",
             footnote="Footnote caption.")
    html = v4.render_table_block_v4(it, grid_html=lambda m: "<table/>", esc=lambda s: s)
    assert "text-align:left" in html
    assert "margin-left:0" in html
    i_name = html.index("Table S3")
    i_sum = html.index("baseline characteristics")
    i_grid = html.index("<table/>")
    i_cap = html.index("Footnote caption")
    assert i_name < i_sum < i_grid < i_cap


def test_caption_without_footnote_is_title_only():
    it = _It(name="Table 1. Disp", footnote="")
    html = v4.render_table_block_v4(it, grid_html=lambda m: "GRID", esc=lambda s: s)
    assert html.count("Table 1. Disp") == 1
    assert "Table footnotes" not in html


def test_footnotes_rendered_below_grid():
    it = _It(name="Table S2.", footnote="Abbreviations apply.")
    html = v4.render_table_block_v4(it, grid_html=lambda m: "GRID", esc=lambda s: s)
    assert html.index("GRID") < html.index("Table footnotes")
    assert "Abbreviations apply" in html


def test_section14_home_tag(monkeypatch):
    monkeypatch.setenv("CSR_TAG_HOME_SUBSECTION", "1")
    it = _It(name="T1", section="10.1", section_name="Disposition")
    html = v4.render_table_block_v4(
        it, grid_html=lambda m: "G", esc=lambda s: s, tag_home=True
    )
    assert "Home subsection:" in html
    assert "10.1" in html


def test_coverage_map():
    items = [
        _It(name="Table 10.1. Disposition", section="10.1", section_name="Disp"),
        _It(name="Table 11.2. Demographics", section="11.2", section_name="Demo"),
    ]
    html = v4.coverage_map_html(items, esc=lambda s: s, wrap=lambda s: s)
    assert "TLF coverage map" in html
    assert "10.1" in html and "11.2" in html
