import csr_export as ce


def test_strip_letter_markers_only():
    assert ce._strip_leading_sidehead_marker("7(a) Disease Background") == "Disease Background"
    assert ce._strip_leading_sidehead_marker("7a Unmet Medical Need") == "Unmet Medical Need"


def test_decimal_markers_kept():
    t = "7.1.1.1 Study Activities"
    assert ce._strip_leading_sidehead_marker(t) == t
    assert not ce._should_strip_letter_sidehead(t)


def test_build_decimal_not_letter():
    m = ce._build_sidehead_marker("7", [1], 0, marker_style="decimal")
    assert m == "7.1.1 "
    assert "(a)" not in m and "7a" not in m.replace(" ", "")


def test_build_decimal_under_sec95_subsection():
    m = ce._build_sidehead_marker("9.5.1", [1], 0, marker_style="decimal")
    assert m == "9.5.1.1 "
    m3 = ce._build_sidehead_marker("9.5.3", [4], 0, marker_style="decimal")
    assert m3 == "9.5.3.4 "
    assert "(a)" not in m3


def test_section95_renumber_md():
    md = "### Primary endpoint\nText.\n\n### Secondary endpoints\nMore."
    out = ce._renumber_md(md, "9.5.3", [])
    assert "### 9.5.3.1 Primary endpoint" in out
    assert "### 9.5.3.2 Secondary endpoints" in out


def test_sec95_decimal_only_prefix_blocks_letter_marker():
    assert ce._section_under_decimal_only_prefix("9.5.3")
    assert ce._section_under_decimal_only_prefix("9.5.1")
    assert not ce._section_under_decimal_only_prefix("9.1")