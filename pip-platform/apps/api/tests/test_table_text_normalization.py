from types import SimpleNamespace

from pip_api.agents.textable import TableIntelligence, normalize_table_text


def test_normalize_table_text_repairs_mojibake_symbols():
    samples = {
        "Physicianâ€™s Wart Assessment, â‰¥ 3 mm (>3)": "Physician’s Wart Assessment, ≥ 3 mm (>3)",
        "59ÂºF to 77ÂºF": "59ºF to 77ºF",
        "• Primary: change from baseline in HbA1c at Week 52.": "• Primary: change from baseline in HbA1c at Week 52.",
    }

    for damaged, expected in samples.items():
        assert normalize_table_text(damaged) == expected


def test_table_artifact_normalizes_headers_and_rows():
    agent = TableIntelligence()
    region = SimpleNamespace(id="region-1")

    art = agent._artifact(
        region,
        ["Physicianâ€™s Wart Assessment", "Temp (ÂºF)"],
        [["Grade", "59ÂºF to 77ÂºF"], ["A", "• Primary: change from baseline in HbA1c at Week 52."]],
    )

    assert "Physician’s Wart Assessment" in art.markdown
    assert "59ºF to 77ºF" in art.markdown
    assert "• Primary: change from baseline in HbA1c at Week 52." in art.markdown
    assert "â€™" not in art.markdown
    assert "Âº" not in art.markdown
