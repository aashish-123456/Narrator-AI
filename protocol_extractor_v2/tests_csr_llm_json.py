from __future__ import annotations


def test_coerce_json_with_trailing_comma():
    from csr_llm_json import _coerce_json_dict

    d = _coerce_json_dict('{"a": 1,}')
    assert d == {"a": 1}


def test_sections_1_2_system_includes_generic_prompt():
    from csr_llm_json import sections_1_2_system

    s = sections_1_2_system()
    assert "Section 1" in s or "Title Page" in s
    assert "JSON object" in s
