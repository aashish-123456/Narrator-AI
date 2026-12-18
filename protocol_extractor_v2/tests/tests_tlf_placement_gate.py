from __future__ import annotations


def test_foreign_hiv_table_blocked_for_copd_canonical():
    import os

    from csr_tlf_placement_gate import assess_tlf_table

    canon = {"study_id": "208657", "product": "mepolizumab", "indication": "COPD"}
    blob = "valganciclovir HIV load Cox model four treatment groups"
    r = assess_tlf_table(canon, "Table S7 Primary endpoint mortality", blob)
    assert r.allowed
    assert r.would_block
    assert r.identity_status == "FOREIGN"

    os.environ["CSR_ENFORCE_TLF_IDENTITY"] = "1"
    try:
        r2 = assess_tlf_table(canon, "Table S7 Primary endpoint mortality", blob)
        assert not r2.allowed
        assert r2.enforced
    finally:
        os.environ.pop("CSR_ENFORCE_TLF_IDENTITY", None)


def test_copd_table_allowed_with_shared_tokens():
    from csr_tlf_placement_gate import assess_tlf_table

    canon = {"study_id": "208657", "product": "mepolizumab", "indication": "COPD exacerbations"}
    r = assess_tlf_table(
        canon,
        "Disposition",
        "Screening randomized mepolizumab 100 mg COPD participants",
    )
    assert r.allowed


def test_scrub_summary_removes_supports_section():
    from csr_tlf_placement_gate import scrub_summary_register

    s = "Purpose text. This table supports Section 11.2 by showing baseline data."
    out = scrub_summary_register(s)
    assert "supports Section" not in out
    assert "Purpose text" in out
