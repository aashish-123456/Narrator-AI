import csr_protocol_ref_scrub as prs


def test_remap_protocol_investigational_plan():
    assert "Section 9.1" in prs.scrub_protocol_section_refs("see Section 6.1 for design")


def test_remove_dangling_protocol_ref():
    out = prs.scrub_protocol_section_refs("Dosing as described in Section 14.2.1 of the protocol.")
    assert "Section 14.2.1" not in out
    assert "Dosing" in out


def test_keep_csr_section_ref():
    t = "Results are in Section 11.5.1."
    assert prs.scrub_protocol_section_refs(t) == t


def test_strip_see_section_parenthetical():
    out = prs.scrub_protocol_section_refs(
        "The schedule is listed (see Section 6.1.1) in the protocol."
    )
    assert "Section 6.1.1" not in out
    assert "schedule" in out.lower()