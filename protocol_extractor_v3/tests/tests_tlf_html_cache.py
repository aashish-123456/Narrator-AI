"""TLF HTML cache for faster Rebuild CSR."""
from types import SimpleNamespace

import csr_export as ce


def test_tlf_html_cache_hit(monkeypatch):
    monkeypatch.setenv("CSR_TLF_HTML_CACHE", "1")
    ce._TLF_HTML_CACHE.clear()
    ce._WORD_FILL_PROF = {"tlf_html_cache_hit": 0, "tlf_html_cache_miss": 0}
    calls = {"n": 0}

    def _fake_tlf_html(items, *, tag_home_subsection=False):
        calls["n"] += 1
        return "<p>cached-test</p>"

    monkeypatch.setattr(ce, "_tlf_html", _fake_tlf_html)
    it = SimpleNamespace(
        key="k1",
        name="Table S1",
        markdown="|a|b|\n|---|---|\n|1|2|",
        summary="Summary text.",
        footnote="",
        formal_caption="",
    )
    a = ce._tlf_html_cached(it)
    b = ce._tlf_html_cached(it)
    assert a == b
    assert calls["n"] == 1
    ce._WORD_FILL_PROF = None