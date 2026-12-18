import csr_assembly as asm


def test_table_s1_opener():
    raw = (
        "Table S1: Primary and secondary efficacy endpoints and definitions presents "
        "the primary and secondary efficacy endpoints for treated attacks."
    )
    out = asm.normalize_table_summary_opener(
        "Table S1: Primary and secondary efficacy endpoints and definitions", raw)
    assert out.lower().startswith("the table below presents")
    assert "table s1" not in out.lower()


def test_this_table_phrase():
    raw = "This table presents the schedule of assessments for the study."
    out = asm.normalize_table_summary_opener("Schedule of Assessments", raw)
    assert out == "The table below presents the schedule of assessments for the study."


def test_idempotent_below():
    raw = "The table below presents baseline demographics for 88 participants."
    out = asm.normalize_table_summary_opener("Table S3", raw)
    assert out == raw


def test_table_below_summaries_misspelling():
    # Dec-15 review: "Table 3 below summaries the ICEs …" was not stripped (no "below"/"summaries"
    # in the opener verbs) -> rendered a doubled "Table 3Table 3 …". It must normalize cleanly.
    raw = "Table 3 below summaries the ICEs and corresponding strategies for the primary endpoints."
    out = asm.normalize_table_summary_opener("Table 3", raw)
    assert out.lower().startswith("the table below presents")
    assert "table 3table 3" not in out.lower()
    assert "below summaries" not in out.lower()