import csr_build_timing as cbt


def test_composer_e2e_timing_md_splits_llm_and_word():
    md = cbt.composer_e2e_timing_md(
        {"total_s": 300, "stages": []},
        {
            "total_s": 4600,
            "stages": [{"stage": "word_fill_template", "delta_s": 4500, "tlf_html_s": 12.0}],
        },
    )
    assert "Step 1 LLM **300s**" in md
    assert "Step 3 Word **4600s**" in md
    assert "fill_template" in md