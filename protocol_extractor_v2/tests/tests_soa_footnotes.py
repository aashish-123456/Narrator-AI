"""SoA footnote merge: protocol legend on the shared schedule item (§9.5.1 / §9.1.1 / §9.2)."""
import re

import csr_assembly as CA


def test_soe_footnote_scrub_removes_page_bleed():
    import csr_export as ex

    raw = (
        "c. End-of-Study Visit within 30 days. "
        "Deucrictibant Pharvaris Netherlands B.V. Protocol Amendment 4.1: PHA022121-C306 "
        "17 January 2025 Confidential Page 36 of 92 completed the End-of-Study Visit."
    )
    clean = ex._scrub_soe_footnote_sentence(raw)
    assert "Confidential Page" not in clean
    assert "Pharvaris Netherlands" not in clean
    assert "completed the End-of-Study Visit" in clean


def test_soa_markdown_primary_grid_only_drops_duplicate_tail():
    md = (
        "**Schedule of Events**\n\n"
        "| A | B |\n|---|---|\n| x | y |\n\n"
        "**Table footnotes:**\n\n"
        "Abbreviations: AE = adverse event.\n\n"
        "**Schedule of Events**\n\n"
        "| A | B |\n|---|---|\n| z | z |\n"
    )
    out = CA._soa_markdown_primary_grid_only(md)
    assert "| x | y |" in out
    assert "Table footnotes" not in out
    assert "| z | z |" not in out
    assert out.count("Schedule of Events") == 1


def test_merge_soa_replaces_partial_pdf_footnotes_with_protocol_lift():
    class _Soa:
        markdown = (
            "**Schedule of Events**\n\n"
            "| A | B |\n|---|---|\n| x | y |\n\n"
            "**Table footnotes:**\n\n"
            "Abbreviations: AE = adverse event.\n"
            "a. partial only.\n\n"
            "**Schedule of Events**\n\n"
            "| dup | dup |\n"
        )

    soa = _Soa()

    def _fake_lift(_proto):
        return (
            "Abbreviations: AE = adverse event; HAE = hereditary angioedema.\n"
            "a. Screening may take up to 4 weeks.\n"
            "b. Day 1 may be virtual.\n"
            "c. End-of-study visit timing.\n"
            "d. Informed consent details.\n"
        )

    orig = CA._best_protocol_soe_footnotes
    try:
        CA._best_protocol_soe_footnotes = lambda _p: _fake_lift(_p)
        CA.merge_soa_invest_plan_footnotes(soa, object())
        assert soa.markdown.count("**Table footnotes:**") == 1
        assert "d. Informed consent" in soa.markdown
        assert "| dup |" not in soa.markdown
        foot = CA._soa_footnote_text(soa.markdown)
        assert len(re.findall(r"(?m)^[a-z]\.\s", foot)) >= 4
    finally:
        CA._best_protocol_soe_footnotes = orig