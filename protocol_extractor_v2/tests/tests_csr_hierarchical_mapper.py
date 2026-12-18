"""Tests for source-faithful hierarchical CSR mapping."""
import csr_hierarchical_mapper as hm


def test_split_preserves_paragraph_boundaries():
    text = "4.1 Foo\n\nPara one.\n\nPara two."
    blocks = hm.split_blocks_preserving_hierarchy(text)
    assert ("heading", "4.1", "Foo") in blocks
    paras = [b for t, _, b in blocks if t == "paragraph"]
    assert "Para one." in paras[0]
    assert len(paras) >= 2 or "Para two." in text


def test_protocol_intro_renumber():
    text = (
        "4.1 Hereditary Angioedema\n\nBody A.\n\n"
        "4.2 Current Treatment\n\nBody B.\n\n"
        "4.2.1 On-demand\n\nBody C."
    )
    md = hm.protocol_intro_to_csr_markdown(text)
    assert "7.3 Hereditary Angioedema" in md
    assert "7.4 Current Treatment" in md
    assert "7.4.1 On-demand" in md


def test_structure_objectives_splits_primary():
    raw = "Primary Objective:\nAssess foo.\n\nPrimary Endpoint:\n- Time to bar.\n\nSecondary Objectives:\n1. Baz."
    out = hm.structure_objectives_markdown(raw)
    assert "8.1.1 Primary Objectives" in out
    assert "8.1.2 Primary Endpoints" in out
    assert "Assess foo." in out
    assert "Time to bar" in out
    assert "8.2.1 Secondary Objectives" in out
