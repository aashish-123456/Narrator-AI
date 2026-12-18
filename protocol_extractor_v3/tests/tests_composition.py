"""Composer (csr_composition.py) unit + export-seam tests  — CMP-U01..U21, CMP-I01/I02.

Pure-logic: no Streamlit, no Word COM, no LLM. Run with the app interpreter + venv PYTHONPATH.
"""
from __future__ import annotations

import copy
import pytest

import csr_composition as cc


# ----------------------------------------------------------------- helpers
class FakeItem:
    """Minimal stand-in for a CSRItem / TLF item (what the Composer consumes)."""
    def __init__(self, key, name=None, source="tlf"):
        self.key = key
        self.name = name or key
        self.source = source


def mk_table(tid, section="14", title=None, status=cc.ST_SELECTED, order=0, ttype="OTHER"):
    return cc.CompTable(
        table_id=tid,
        table_title=title or tid,
        target_section=section,
        original_section=section,
        status=status,
        display_order=order,
        table_type=ttype,
    )


def mk_comp(*tables, study_key="TEST-STUDY"):
    comp = cc.Composition(study_key=study_key)
    for t in tables:
        comp.tables[t.table_id] = t
    return comp


# ================================================================= 5a. Build & placement
def test_CMP_U01_build_places_every_table():
    items = [FakeItem(f"t{i}", f"Table {i}") for i in range(5)]
    comp = cc.build_composition(items, page=None, study_key="S1")
    placed = sum(1 for t in comp.tables.values() if t.status == cc.ST_SELECTED)
    excluded = len(comp.excluded())
    assert len(comp.tables) == len(items)          # nothing silently dropped
    assert placed + excluded == len(items)
    assert all(t.status == cc.ST_SELECTED for t in comp.tables.values())  # all start selected


def test_CMP_U02_recommend_routes_every_item():
    items = [FakeItem(f"t{i}") for i in range(4)]
    rec = cc.recommend_placement(items, page=None)
    assert set(rec) == {it.key for it in items}     # every item routed, none unassigned
    assert all(v for v in rec.values())             # to a real section string


def test_CMP_U02b_recommend_empty_is_empty():
    assert cc.recommend_placement([], page=None) == {}


def test_CMP_U03_to_dict_round_trip_stable():
    comp = mk_comp(mk_table("a"), mk_table("b", order=1))
    d1 = comp.to_dict()
    d2 = comp.to_dict()
    assert d1 == d2
    assert d1["tables"]["a"]["table_id"] == "a"
    assert cc.CompTable("x", "X").to_dict()["status"] == cc.ST_SELECTED


def test_CMP_U04_counts_match_ordered():
    comp = mk_comp(mk_table("a", "12.1"), mk_table("b", "12.1", order=1),
                   mk_table("c", "14"))
    assert comp.counts("12.1")["selected"] == len(comp.ordered("12.1")) == 2
    assert comp.counts("14")["selected"] == 1


def test_CMP_U05_sections_present_includes_all_12_and_nonempty():
    comp = mk_comp(mk_table("a", "14"))
    present = dict(comp.sections_present())
    assert "14" in present                      # non-empty section shown
    assert all(n in present for n, _ in cc.SECTION_CATALOG if n.startswith("12"))  # all §12 shown


# ================================================================= 5b. Edit operations
def test_CMP_U06_deselect_excludes_and_preserves():
    comp = mk_comp(mk_table("a", "12.1"))
    cc.deselect(comp, "a")
    assert comp.tables["a"].status == cc.ST_EXCLUDED
    assert comp.tables["a"] in comp.excluded()
    assert comp.ordered("12.1") == []           # gone from section
    assert "a" in comp.tables                    # NOT destroyed (restorable)


def test_CMP_U07_select_reincludes():
    comp = mk_comp(mk_table("a", "12.1", status=cc.ST_EXCLUDED))
    cc.select(comp, "a")
    assert comp.tables["a"].status == cc.ST_SELECTED
    assert comp.tables["a"] in comp.ordered("12.1")


def test_CMP_U08_restore_to_named_section():
    comp = mk_comp(mk_table("a", "12.1", status=cc.ST_EXCLUDED))
    cc.restore(comp, "a", section="12.3")
    assert comp.tables["a"].status == cc.ST_SELECTED
    assert comp.tables["a"].target_section == "12.3"
    assert comp.tables["a"] in comp.ordered("12.3")


def test_CMP_U09_move_relocates_no_duplicate():
    comp = mk_comp(mk_table("a", "14"), mk_table("b", "12.1"))
    cc.move(comp, "a", "12.1")
    assert comp.tables["a"].target_section == "12.1"
    assert comp.ordered("14") == []                              # left old section
    ids_12_1 = [t.table_id for t in comp.ordered("12.1")]
    assert ids_12_1.count("a") == 1 and "a" in ids_12_1          # exactly one instance


def test_CMP_U10_reorder_sets_exact_order():
    comp = mk_comp(mk_table("a", "12.1", order=0), mk_table("b", "12.1", order=1),
                   mk_table("c", "12.1", order=2))
    cc.reorder(comp, "12.1", ["c", "a", "b"])
    assert [t.table_id for t in comp.ordered("12.1")] == ["c", "a", "b"]


def test_CMP_U10b_reorder_unknown_id_does_not_crash():
    comp = mk_comp(mk_table("a", "12.1"))
    cc.reorder(comp, "12.1", ["ghost", "a"])     # unknown id ignored
    assert [t.table_id for t in comp.ordered("12.1")] == ["a"]


def test_CMP_U11_bulk_applies_to_many():
    comp = mk_comp(mk_table("a", "12.1"), mk_table("b", "12.1"), mk_table("c", "12.1"))
    cc.bulk(comp, ["a", "b"], "REMOVE")
    assert comp.tables["a"].status == cc.ST_EXCLUDED
    assert comp.tables["b"].status == cc.ST_EXCLUDED
    assert comp.tables["c"].status == cc.ST_SELECTED


def test_CMP_U12_reorder_partial_list_drops_nothing():
    comp = mk_comp(mk_table("a", "12.1", order=0), mk_table("b", "12.1", order=1),
                   mk_table("c", "12.1", order=2))
    cc.reorder(comp, "12.1", ["c"])              # only one id given
    assert {t.table_id for t in comp.ordered("12.1")} == {"a", "b", "c"}   # none lost


# ============================================================ 5c. Semantic guard / renumber
def test_CMP_U13_semantic_guard_safe_branches():
    comp = mk_comp(mk_table("a", "14", ttype="OTHER"))
    assert cc.semantic_mismatch(comp, "a", "14") == ""       # non-§12 never warns
    assert cc.semantic_mismatch(comp, "ghost", "12.1") == ""  # unknown id


def test_CMP_U14_semantic_guard_returns_str():
    comp = mk_comp(mk_table("a", "12.1", ttype="OTHER"))
    out = cc.semantic_mismatch(comp, "a", "12.1")
    assert isinstance(out, str)                               # warning or "" — never raises


def test_CMP_U15_renumber_contiguous_after_remove():
    comp = mk_comp(mk_table("a", "12.1", order=0), mk_table("b", "12.1", order=1),
                   mk_table("c", "12.1", order=2))
    cc.deselect(comp, "b")
    orders = [t.display_order for t in comp.ordered("12.1")]
    assert orders == list(range(len(orders)))                 # 0..n-1, no gaps


def test_CMP_U16_move_then_back_is_contiguous():
    comp = mk_comp(mk_table("a", "12.1"), mk_table("b", "12.3"))
    cc.move(comp, "a", "12.3")
    cc.move(comp, "a", "12.1")
    assert [t.display_order for t in comp.ordered("12.1")] == [0]
    assert [t.display_order for t in comp.ordered("12.3")] == [0]


# ========================================================= 5d. Versioning / snapshot / persist
def test_CMP_U17_every_op_audits_and_bumps_version():
    comp = mk_comp(mk_table("a", "12.1"), mk_table("b", "12.1"))
    base_audit, base_ver = len(comp.audit), comp.version
    cc.deselect(comp, "a")
    cc.reorder(comp, "12.1", ["b"])
    assert len(comp.audit) > base_audit
    assert comp.version > base_ver
    assert comp.audit[-1]["action"] in ("REORDER", "REMOVE")


def test_CMP_U18_to_dict_is_undo_snapshot():
    comp = mk_comp(mk_table("a", "12.1", order=0), mk_table("b", "12.1", order=1))
    snap = copy.deepcopy(comp.to_dict())          # UI snapshots BEFORE the op
    cc.reorder(comp, "12.1", ["b", "a"])
    # snapshot is frozen (deep) and still reflects the pre-op order -> UI can restore it
    assert snap["tables"]["a"]["display_order"] == 0
    assert comp.tables["b"].display_order == 0    # live state changed
    assert comp.to_dict() != snap                  # op is observable


def test_CMP_U19_save_load_snapshot_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(cc, "_store_dir", lambda: str(tmp_path))
    comp = mk_comp(mk_table("a", "12.1"), study_key="RAPIDe-3")
    path = cc.save_snapshot(cc.finalize_snapshot(comp))
    assert path
    loaded = cc.load_snapshots("RAPIDe-3")
    assert len(loaded) == 1
    assert loaded[0]["study_key"] == "RAPIDe-3"


def test_CMP_U20_snapshots_are_per_study_isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(cc, "_store_dir", lambda: str(tmp_path))
    cc.save_snapshot(cc.finalize_snapshot(mk_comp(mk_table("a"), study_key="RAPIDe-3")))
    cc.save_snapshot(cc.finalize_snapshot(mk_comp(mk_table("b"), study_key="oncology")))
    assert len(cc.load_snapshots("RAPIDe-3")) == 1   # no cross-study bleed
    assert len(cc.load_snapshots("oncology")) == 1


def test_CMP_U21_finalize_captures_selected_and_excluded():
    comp = mk_comp(mk_table("a", "12.1"), mk_table("b", "12.1"))
    cc.deselect(comp, "b")
    snap = cc.finalize_snapshot(comp)
    by_id = {t["table_id"]: t for t in snap["tables"]}
    assert by_id["a"]["selected"] is True
    assert by_id["b"]["selected"] is False
    assert snap["composition_version"] == f"v{comp.version}"


# ================================================================= 5e. Composer -> export seam
def test_CMP_I01_export_only_selected_in_order():
    items = [FakeItem("a"), FakeItem("b"), FakeItem("c")]
    comp = mk_comp(mk_table("a", "12.1", order=0), mk_table("b", "12.1", order=1),
                   mk_table("c", "12.1", order=2))
    cc.reorder(comp, "12.1", ["c", "a", "b"])
    out = cc.sections_for_export(comp, items)
    assert [it.key for it in out["12.1"]] == ["c", "a", "b"]   # composed order honoured


def test_CMP_I02_excluded_table_absent_from_export():
    items = [FakeItem("a"), FakeItem("b")]
    comp = mk_comp(mk_table("a", "12.1"), mk_table("b", "12.1"))
    cc.deselect(comp, "b")
    out = cc.sections_for_export(comp, items)
    exported = {it.key for sec in out.values() for it in sec}
    assert "a" in exported and "b" not in exported
    assert "b" in cc.excluded_keys(comp)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
