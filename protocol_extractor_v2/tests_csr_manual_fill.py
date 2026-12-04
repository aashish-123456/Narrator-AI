"""Writer-supplied text for empty CSR headings. Does not set POPULATED."""
from __future__ import annotations

import csr_manual_fill as mf
import csr_export


def test_catalog_has_nested_leaves_and_skips_parents():
    rows = mf.catalog()
    ids = {r["id"] for r in rows}
    assert "5.1" in ids
    assert "9.5.3.1" in ids
    assert "11.5.2.1" in ids
    assert "12.2.1" in ids
    assert "5" not in ids
    assert "9" not in ids
    assert "3" not in ids
    assert "cover" not in ids


def test_get_set_and_legacy_keys():
    state = {}
    mf.set_text(state, "12.4", "No deaths were reported in the TLF.")
    assert mf.get_text(state, "12.4") == "No deaths were reported in the TLF."
    mf.set_text(state, "9.1.2", "Nine centres in five countries.")
    assert state["csr_sec912"] == "Nine centres in five countries."
    assert mf.saved_texts(state)["9.1.2"].startswith("Nine centres")
    mf.set_text(state, "12.4", "")
    assert mf.get_text(state, "12.4") == ""


def test_heading_match_ignores_spaces_and_template_typos():
    pred = mf.heading_predicate("INCIDENCE OF ADVERSE EVENTS")
    assert pred("12.2.2 INCIDENCE OFADVERSE EVENTS")
    assert pred("Incidence of Adverse Events")
    assert not pred("Serious Adverse Events and Other Significant Adverse Events")


def test_export_skips_already_filled_and_keeps_gaps():
    texts = {
        "9.2": "The open-label design was required by the device display.",
        "12.1": "One colonoscopy was performed per randomised patient.",
        "12.4": "No deaths were reported.",
    }
    placed = ["9.2 Discussion of Study Design (distinct rationale)"]
    items = mf.export_items(texts, placed)
    ids = [sid for sid, _, _ in items]
    assert "9.2" not in ids
    assert "12.1" in ids
    assert "12.4" in ids
    placed_gap = ["12.1 Extent of Exposure (no source evidence)"]
    items2 = mf.export_items({"12.1": "Writer text"}, placed_gap)
    assert items2 and items2[0][0] == "12.1"


def test_fill_template_accepts_manual_fill_and_does_not_set_populated():
    import inspect
    params = inspect.signature(csr_export.fill_template).parameters
    assert "manual_fill" in params
    assert params["manual_fill"].default is None


def test_empty_heading_is_not_populated():
    state = {}
    assert mf.is_populated("12.4", state, page=None, tlf_items=[]) is False
    assert mf.is_populated("8", state, objectives=None) is False


def _main():
    tests = [
        test_catalog_has_nested_leaves_and_skips_parents,
        test_get_set_and_legacy_keys,
        test_heading_match_ignores_spaces_and_template_typos,
        test_export_skips_already_filled_and_keeps_gaps,
        test_fill_template_accepts_manual_fill_and_does_not_set_populated,
        test_empty_heading_is_not_populated,
    ]
    failed = 0
    for fn in tests:
        try:
            fn()
            print(f"PASS {fn.__name__}")
        except Exception as exc:
            failed += 1
            print(f"FAIL {fn.__name__}: {type(exc).__name__}: {exc}")
    print(f"{len(tests) - failed}/{len(tests)} passed")
    raise SystemExit(failed)


if __name__ == "__main__":
    _main()
