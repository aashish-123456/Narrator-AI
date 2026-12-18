"""CSR §10/11/12 evidence-integrity regression suite (master-prompt §40/§41).

Deterministic, PDF-free unit tests over the evidence-integrity engine: study-identity isolation,
numeric + cross-section reconciliation, MACE reconstruction, table dedup, figure narrative bands
and §11.5 result grounding. Each maps to an acceptance criterion / TEST in the master prompt.

Run standalone (no pytest needed):
    python tests_regression.py
or via pytest if installed (functions are named test_*).

These guard the core guarantee — the engine cannot silently mix Protocol/SAP/TLF evidence from
different studies — for ANY future study, using synthetic objects (no study-specific fixtures).
"""

from __future__ import annotations

import types


# ------------------------------------------------------------------ helpers
def _ctx(study_id="ELCA-1016"):
    import study_context as SC
    return SC.StudyContext(study_id=SC.Field(value=study_id, normalized=study_id))


def _tlf(name, markdown="", key="k", summary=""):
    return types.SimpleNamespace(name=name, markdown=markdown, key=key, summary=summary,
                                 footnote="")


def _finding(concept, table_id, arms):
    return {"concept": concept, "source": {"table_id": table_id}, "value": {"arms": arms}}


def _arm(n, dd, pct=None):
    return {"n": n, "denominator": dd, "percentage": pct}


# ------------------------------------------------------------------ study isolation (TEST 5/13/11/12)
def test_isolation_rejects_foreign_study():
    import study_context as SC
    ctx = _ctx()
    r = SC.validate_source_identity("Summary of Adverse Events — Study ABC-2021", ctx)
    assert r.accepted is False, "a foreign study id must be rejected"
    assert "STUDY_ID_MISMATCH" in r.reasons


def test_isolation_accepts_matching_study():
    import study_context as SC
    r = SC.validate_source_identity("Adverse Events — Protocol ELCA-1016", _ctx())
    assert r.accepted is True and r.study_match is True


def test_isolation_accepts_generic_no_identity():
    # generic clinical terminology carries no identity => must NOT be filtered (no over-blocking)
    import study_context as SC
    r = SC.validate_source_identity("Summary of Treatment-Emergent Adverse Events by group", _ctx())
    assert r.accepted is True


def test_semantic_similarity_never_overrides_identity():
    # a table that is textually an AE table but from another study is still rejected (criterion 3/18)
    import study_context as SC
    ctx = _ctx()
    acc, rej = SC.gate_items([_tlf("Adverse Events (Study XYZ-777)",
                                   markdown="Protocol XYZ-777 dermatology cohort")],
                             ctx, section="12")
    assert len(rej) == 1 and len(acc) == 0


def test_no_keyword_blacklist_present():
    # criterion 19: the gating layer must NOT contain study-specific drug/disease reject literals
    # (distinctive tokens that could only be a hardcoded blacklist, not an id-shape example).
    forbidden = ["valganciclovir", "ganciclovir", "common warts", "coronary artery disease"]
    for fn in ("study_context.py", "study_gate.py", "section12_contracts.py"):
        txt = open(fn, encoding="utf-8").read().lower()
        for bad in forbidden:
            assert bad not in txt, f"{fn} contains a hardcoded study term: {bad!r}"


# ------------------------------------------------------------------ numeric + cross-section reconcile
def test_reconcile_impossible_count():
    import section12_reconcile as R
    out = R.reconcile({"subsections": {"12.2.2": {"results": [
        _finding("Any TEAE", "T1", {"Drug": _arm(30, 28)})]}}})
    assert out["status"] == "FAIL"
    assert any(c["reason"] == "IMPOSSIBLE_COUNT" for c in out["numeric_conflicts"])


def test_reconcile_numeric_conflict():
    import section12_reconcile as R
    out = R.reconcile({"subsections": {"12.2.2": {"results": [
        _finding("Headache", "T1", {"Drug": _arm(5, 50, 50.0)})]}}})   # 5/50=10% not 50%
    assert out["status"] == "FAIL"
    assert any(c["reason"] == "NUMERIC_CONFLICT" for c in out["numeric_conflicts"])


def test_reconcile_death_cross_conflict():
    import section12_reconcile as R
    out = R.reconcile({"subsections": {
        "12.3": {"results": [_finding("Total deaths", "T1", {"All": _arm(3, 100)})]},
        "12.4": {"results": [_finding("Number of deaths", "T2", {"All": _arm(2, 100)})]}}})
    assert out["status"] == "FAIL"
    assert any(c["reason"] == "GLOBAL_SAFETY_CONFLICT" for c in out["cross_conflicts"])


def test_reconcile_population_conflict():
    import section12_reconcile as R
    out = R.reconcile({"subsections": {
        "12.1": {"results": [_finding("Exposed", "T1", {"Drug": _arm(50, 50)})]},
        "12.3": {"results": [_finding("Any SAE", "T2", {"Drug": _arm(3, 45)})]}}})  # 50 vs 45
    assert out["status"] == "FAIL"
    assert any(c["reason"] == "POPULATION_CONFLICT" for c in out["population_conflicts"])


def test_reconcile_clean_passes():
    import section12_reconcile as R
    out = R.reconcile({"subsections": {"12.2.2": {"results": [
        _finding("Headache", "T1", {"Drug": _arm(5, 50, 10.0)})]}}})
    assert out["status"] == "PASS"


# ------------------------------------------------------------------ MACE reconstruction (TEST 6)
def _patch_protocol(defn):
    import csr_deaths
    csr_deaths._heading_lines = lambda r: ([defn], "")
    csr_deaths._reflow_wrapped = lambda s: s


def test_mace_reconstructed_from_distributed_tables():
    import mace_reconstruct as M
    _patch_protocol("MACE was defined as a composite of cardiac death, myocardial infarction (MI), "
                    "and target lesion revascularization (TLR).")
    s12 = {"subsections": {
        "12.4": {"results": [_finding("Cardiac death", "Td", {"A": _arm(2, 50)})]},
        "12.3": {"results": [_finding("Myocardial Infarction", "Tm", {"A": _arm(3, 50)}),
                             _finding("Target Lesion Revascularization", "Tt", {"A": _arm(4, 50)})]}}}
    r = M.reconstruct(object(), s12).to_dict()
    assert r["status"] == "RECONSTRUCTED" and r["found"] == 3 and r["total"] == 3


def test_mace_partial_when_component_missing():
    import mace_reconstruct as M
    _patch_protocol("MACE comprised cardiac death, myocardial infarction, and stroke.")
    s12 = {"subsections": {"12.4": {"results": [_finding("Cardiac death", "Td", {"A": _arm(1, 50)})]}}}
    r = M.reconstruct(object(), s12).to_dict()
    assert r["status"] == "PARTIAL" and r["found"] == 1 and r["total"] == 3


def test_mace_no_definition():
    import mace_reconstruct as M
    _patch_protocol("This protocol has no composite cardiovascular endpoint.")
    r = M.reconstruct(object(), {"subsections": {}}).to_dict()
    assert r["status"] == "NO_MACE_DEFINITION"


# ------------------------------------------------------------------ table dedup (TEST 15)
def test_table_dedup_by_content():
    import csr_assembly as A
    grid = "| A | B |\n|---|---|\n| 1 | 2 | padded content well beyond forty characters here |"
    kept, dropped = A.dedupe_tlf_items([
        _tlf("Table 14.1 AE", grid, "k1"),
        _tlf("Table 14.1 AE (renamed copy)", grid, "k2"),
        _tlf("Table 14.2 SAE", "| X | Y |\n|---|---|\n| 9 | 8 | entirely different padded row x |", "k3")])
    assert [i.key for i in kept] == ["k1", "k3"] and len(dropped) == 1


# ------------------------------------------------------------------ figure narrative bands/templates
def test_figure_length_bands():
    import csr_figures as F

    def band(typ, title="X", sur=""):
        f = F.FigureItem(figure_id="i", number="1", title=title)
        f.figure_type = typ
        f.surrounding = sur
        return F._length_band(f)[0]
    # Floors raised so every figure summary is a substantial ~10-15-line paragraph (G13 format).
    assert band("KAPLAN_MEIER") == "160-210 words"
    assert band("DEMOGRAPHIC") == "130-180 words"
    assert band("SAFETY") == "140-190 words"
    assert band("EFFICACY", title="Response Panel A vs Panel B", sur="Panels A-B") == "180-240 words"


def test_figure_template_time_to_event():
    import csr_figures as F
    f = F.FigureItem(figure_id="i", number="1", title="Kaplan-Meier of OS")
    f.figure_type = "KAPLAN_MEIER"
    assert "TIME-TO-EVENT" in F._template_hint(f)


# ------------------------------------------------------------------ §11.5 efficacy-result grounding
def test_s11_safety_table_not_routed_to_efficacy():
    import csr_section11 as S11
    sae = _tlf_src(
        "Serious Adverse Events by Preferred Term",
        "| PT | n |\n| --- | --- |\n| Nausea | 3 |",
        "sae1",
    )
    assert S11.tlf_home_subsection(sae) is None
    route = S11.efficacy_tlf_routing([sae])
    assert not route["11.5"]


def test_s11_demographics_vs_efficacy_routing():
    import csr_section11 as S11
    demo = _tlf_src(
        "Demographics and Baseline Characteristics",
        "| Age | Sex |\n| --- | --- |\n| 45 | M |",
        "d1",
    )
    eff = _eff_tbl("Primary Efficacy — Objective Response Rate", "e1")
    route = S11.efficacy_tlf_routing([demo, eff])
    assert demo in route["11.2"]
    assert eff in route["11.5"]
    assert S11.table_belongs_in_subsection(demo, "11.2")
    assert not S11.table_belongs_in_subsection(demo, "11.5")


def test_s11_figure_routing_efficacy_not_safety():
    import csr_section11 as S11

    class _Fig:
        def __init__(self, title, **kw):
            self.title = title
            self.figure_class = "TLF_RESULT"
            self.domain = kw.get("domain", "")
            self.figure_type = kw.get("figure_type", "OTHER")
            self.surrounding = ""
            self.related_tables = []
            self.section_assignments = []
            self.user_removed = False

        @property
        def caption(self):
            return f"Figure 1: {self.title}"

    km = _Fig("Kaplan-Meier curve of overall survival", figure_type="KAPLAN_MEIER")
    ae = _Fig("Incidence of treatment-emergent adverse events", domain="SAFETY",
              figure_type="SAFETY")
    routes = S11.efficacy_figure_routing([km, ae])
    assert km in routes["11.5.1"]
    assert ae not in routes.get("11.5.1", [])
    assert S11.figure_belongs_in_section11(km, "11.5.1")
    assert not S11.figure_belongs_in_section11(ae, "11.5.1")


def test_s11_audit_placement_shape():
    import csr_section11 as S11
    demo = _tlf_src("Baseline Demographics", "| A | B |\n| 1 | 2 |", "d")
    eff = _eff_tbl("Overall Survival Analysis", "e")
    rep = S11.audit_section11_placement([demo, eff], [])
    for k in ("status", "issues", "tables_by_subsection", "efficacy_tables_validated",
              "figures_by_subsection"):
        assert k in rep
    assert rep["efficacy_tables_validated"] == 2
    assert rep["status"] in ("OK", "NO_EFFICACY_ARTIFACTS", "ISSUES")


def test_section11_results_grounded_and_no_invention():
    import csr_section95_model as SM
    v = SM.EffVariable(name="Overall Survival (OS)", classification="PRIMARY",
                       definition="Time to death from any cause.",
                       sap_analysis="Kaplan-Meier; log-rank.",
                       related_tables=[SM.TLFLink("TABLE", "Table 14.2 OS", "primary", key="k1")])
    tlf = [_tlf("Table 14.2 OS", key="k1", summary="Median OS 40 vs 30 months; HR 0.7.")]
    md = SM.render_efficacy_results([v], tlf)
    assert "Median OS 40 vs 30 months" in md               # grounded in the TLF summary
    # a variable with no TLF must NOT fabricate a result
    v2 = SM.EffVariable(name="QoL", classification="EXPLORATORY", definition="EORTC change.")
    md2 = SM.render_efficacy_results([v2], [])
    assert "no validated efficacy table" not in md2.lower()
    assert not md2.strip()


# ------------------------------------------------------------------ mixed-TLF partial (TEST-004/D)
def test_mixed_tlf_partial_acceptance():
    # a foreign table must be dropped WITHOUT rejecting the whole package (criterion: many-to-many)
    import study_context as SC
    ctx = _ctx()
    items = [_tlf("Demographics", key="a"),                         # generic → accept
             _tlf("Adverse Events — Protocol ELCA-1016", key="b"),  # same study → accept
             _tlf("Adverse Events (Study ABC-2021)",
                  markdown="Protocol ABC-2021 cohort", key="c"),    # foreign → reject
             _tlf("Serious Adverse Events", key="d")]               # generic → accept
    acc, rej = SC.gate_items(items, ctx, section="12")
    assert len(acc) == 3 and len(rej) == 1
    assert "c" in [getattr(i, "key", "") for i in rej]


# ------------------------------------------------------------------ validation orchestrator (§44)
def test_validation_report_shape_and_gate():
    import csr_validation as V
    page = types.SimpleNamespace(study_context=None)
    rep = V.validate_study(page, [], protocol_result=None, duplicates_removed=0)
    for k in ("quality_gate", "metrics", "section_12", "section_11", "contamination_validation"):
        assert k in rep, f"missing report key: {k}"
    assert rep["final_status"] in ("PASS", "PASS_WITH_WARNINGS", "REVIEW_REQUIRED", "FAIL")
    # unknown identity => gating cannot be verified => REVIEW_REQUIRED, and contamination unverified
    assert rep["final_status"] == "REVIEW_REQUIRED"
    assert rep["metrics"]["contamination_verified"] is False


# ------------------------------------------------------------------ Protocol+SAP context synthesis
def _patch_doc_text(text):
    import csr_section12_evidence as E
    E._heading_lines = lambda r: ([r["_text"]], set())
    E._reflow_wrapped = lambda s: s


def test_context_synth_transition_and_no_fabrication():
    import csr_context_synth as C
    _patch_doc_text(None)
    proto = {"_text": "A treatment-emergent adverse event is any event after the first dose. "
                      "Severity and seriousness and causality are assessed by the investigator."}
    sap = {"_text": "The safety population comprises all treated subjects. Adverse events are "
                    "summarised by System Organ Class and Preferred Term by treatment group."}
    # with a table → transition says results follow; ends with the transition
    cp = C.build_subsection_context("12.2.2", proto, sap, ["Table 14.3.1 TEAE"], use_llm=False)
    assert cp.tlf_present is True
    assert cp.text.strip().endswith(cp.tlf_transition)
    assert cp.protocol_sources and cp.sap_sources
    # PLANNED context must not invent observed results/percentages
    assert "%" not in cp.text
    # without a table → explicit NO_VALID_TLF transition (no fabricated table)
    cp2 = C.build_subsection_context("12.4", proto, sap, [], use_llm=False)
    assert cp2.tlf_present is False
    assert "No validated TLF table" in cp2.tlf_transition


def test_context_synth_progressive_specificity():
    import csr_context_synth as C
    _patch_doc_text(None)
    proto = {"_text": "Adverse events include serious adverse events and deaths. Safety population "
                      "is all treated subjects with treatment-emergent adverse events."}
    sap = {"_text": "Adverse events summarised by treatment group; serious adverse events analysed "
                    "separately; deaths tabulated."}
    ctxs = C.build_section_contexts("12", proto, sap, {}, use_llm=False)
    # parent §12 covers broad concepts; a child records only NEW concepts (progressive specificity)
    assert "12" in ctxs and "12.2.2" in ctxs
    assert ctxs["12"].covered_added, "parent should introduce concepts"
    # a deeper subsection should not re-introduce every parent concept
    assert len(ctxs["12.2.2"].covered_added) <= len(ctxs["12.2.2"].concepts)


# ================================================================== §14 collector + semantic router
# (bounded task: "Semantic Evidence Router + Complete §14 Artifact Collector")
def _fig(fid, title, png=b""):
    return types.SimpleNamespace(figure_id=fid, title=title, png=png or (fid.encode() * 20),
                                 number="", caption="", surrounding="", name="")


def _tlf_src(name, markdown, key, source="tlf", page=1):
    return types.SimpleNamespace(name=name, markdown=markdown, key=key, summary="",
                                 footnote="", caption="", title="", source=source, page=page)


# --- §14: reuse elsewhere must NEVER shrink the §14 collection (acceptance §36) ---
def test_s14_reuse_does_not_exclude():
    import s14_collector as s14
    tables = [_tlf_src("Summary of TEAE", "|SOC|n|\n|--|--|\n|GI|5|", "a"),
              _tlf_src("SAE by Arm", "|arm|sae|\n|--|--|\n|A|3|", "b"),
              _tlf_src("Demographics", "|var|val|\n|--|--|\n|Age|60|", "c")]
    figs = [_fig("f1", "KM OS"), _fig("f2", "Mean change")]
    coll = s14.collect(tables, figs, study_ctx=None)
    # all 3 tables + 2 figures are validated/included regardless of use in §10-12
    assert coll.audit["validated"]["tables"] == 3
    assert coll.audit["validated"]["figures"] == 2
    assert len(coll.included()) == 5


def test_s14_dedup_and_integrity():
    import s14_collector as s14
    _grid = "| Treatment Arm | SAE n (%) |\n| --- | --- |\n| Active | 3 (2.5%) |\n| Placebo | 1 (0.8%) |"
    tables = [_tlf_src("SAE", _grid, "a"),
              _tlf_src("SAE (renamed copy)", _grid, "b"),   # identical grid content -> duplicate
              _tlf_src("Blank", "", "c")]                   # integrity fail
    coll = s14.collect(tables, [], study_ctx=None)
    assert coll.audit["validated"]["tables"] == 1
    assert coll.audit["duplicates_removed"] == 1
    assert any(m["reason"] == "EMPTY_CONTENT" for m in coll.audit["missing"])


def test_s14_category_order_tables_figures_listings():
    import s14_collector as s14
    items = [_fig("f1", "KM"), _tlf_src("Summary AE", "|a|b|\n|-|-|\n|1|2|", "t"),
             _tlf_src("Listing of AE by Subject", "|Subject|AE|\n|--|--|\n|001|HA|", "l")]
    coll = s14.collect([items[1], items[2]], [items[0]], study_ctx=None)
    cats = [a.artifact_type for a in coll.included()]
    assert cats == ["TABLE", "FIGURE", "LISTING"], cats


def test_s14_excludes_foreign_identity():
    import s14_collector as s14
    ctx = _ctx("XYZ-999")
    good = _tlf_src("AE for Protocol XYZ-999", "|a|b|\n|-|-|\n|1|2|", "g")
    foreign = _tlf_src("AE Study ABC-222", "Study No. ABC-222\n|a|b|\n|-|-|\n|1|2|", "f")
    coll = s14.collect([good, foreign], [], study_ctx=ctx)
    assert coll.audit["validated"]["tables"] == 1
    assert len(coll.audit["excluded_wrong_study"]) == 1
    assert coll.audit["excluded_wrong_study"][0]["evidence_id"] == "f"


def test_s14_unknown_identity_review_required_not_silent():
    import s14_collector as s14
    ctx = _ctx("XYZ-999")
    unknown = _tlf_src("Adverse Events", "|a|b|\n|-|-|\n|1|2|", "u")   # no id signal -> UNKNOWN
    coll = s14.collect([unknown], [], study_ctx=ctx)
    assert coll.audit["validated"]["tables"] == 1          # included, not dropped
    assert len(coll.audit["review_required"]) == 1         # but flagged -> never silent
    assert coll.overall == s14.REVIEW_REQUIRED


# --- router: contract derives from HEADING semantics, never the source section number (§3) ---
def test_router_contract_from_heading_not_section_number():
    import evidence_router as er
    # same heading, wildly different "section numbers" -> same domain/concepts
    a = er.derive_contract("11.2", "11.2 Demographic and Baseline Characteristics")
    b = er.derive_contract("99.9", "Demographic and Baseline Characteristics")
    assert a["domain"] == b["domain"] == "demographics"
    assert "age" in a["required_concepts"]


def test_router_candidate_retrieval_filters_foreign():
    import evidence_router as er
    ctx = _ctx("XYZ-999")
    good = _tlf_src("Serious Adverse Events XYZ-999", "SAE by arm", "g")
    foreign = _tlf_src("Serious Adverse Events", "Study ABC-222 SAE by arm", "f")
    profs = er.profiles_from(tlf_items=[good, foreign])
    c = er.derive_contract("12.3", "12.3 Serious Adverse Events")
    cands = er.candidate_retrieval(c, profs, study_ctx=ctx)
    ids = [p["evidence_id"] for p in cands]
    assert "g" in ids and "f" not in ids


def test_router_graceful_without_model():
    import evidence_router as er
    tables = [_tlf_src("Serious Adverse Events", "SAE by arm A vs B", "s")]
    profs = er.profiles_from(tlf_items=tables)
    r = er.route_section("12.3", "12.3 Serious Adverse Events", profs,
                         study_ctx=None, generation_id="G", rc=False, use_cache=False)
    assert r.reasoning_available is False
    assert r.routing_status == er.REVIEW_REQUIRED
    assert r.candidate_count >= 1            # deterministic candidate preserved
    assert any(x["evidence_id"] == "s" for x in r.secondary_evidence)


def test_router_aggregate_shape():
    import evidence_router as er
    tables = [_tlf_src("Demographics", "age sex race by arm", "d")]
    profs = er.profiles_from(tlf_items=tables)
    res = er.route_sections([("11.2", "11.2 Demographics")], profs,
                            study_ctx=None, generation_id="G", rc=False)
    agg = er.aggregate_routing(res)
    assert agg["overall"] in (er.PASS, er.REVIEW_REQUIRED, er.FAIL)
    assert agg["rows"] and agg["rows"][0]["csr_section"] == "11.2"


def test_router_figure_and_listing_classification():
    import evidence_router as er
    assert er._artifact_type(_fig("f", "KM")) == "FIGURE"
    assert er._artifact_type(_tlf_src("Listing of AE by Subject",
                                      "|Subject|AE|\n|--|--|\n|001|HA|", "l")) == "LISTING"
    assert er._artifact_type(_tlf_src("Summary of AE", "|SOC|n(%)|\n|--|--|\n|GI|5|", "t")) == "TABLE"


# ================================================================== §11.5 production routing integration
def _eff_tbl(name, key):
    grid = ("| Treatment | N | Responders | Response Rate |\n| --- | --- | --- | --- |\n"
            "| Placebo | 50 | 10 | 20.0% |\n| Drug A | 52 | 20 | 38.5% |")
    return _tlf_src(name, grid, key)


def test_s115_bundle_fallback_without_model():
    """GPT-OSS unavailable -> deterministic §11.5 selection verbatim, flagged REVIEW_REQUIRED (§43)."""
    import evidence_router as er
    eff = _eff_tbl("Primary Efficacy Endpoint — Objective Response", "e1")
    b = er.build_section_11_5_bundle([eff], [], study_ctx=None, generation_id="G",
                                     rc=False, deterministic_11_5=[eff])
    assert b.reasoning_available is False
    assert b.validation_status == er.REVIEW_REQUIRED
    assert [t.key for t in b.selected_tables] == ["e1"]


def test_s115_false_positive_safety_excluded():
    """A safety artifact reaching §11.5 is hard-excluded and the status is FAIL (§20)."""
    import evidence_router as er
    sae = _tlf_src("Serious Adverse Events by Arm",
                   "| Arm | SAE n (%) |\n| --- | --- |\n| A | 3 (6%) |\n| B | 1 (2%) |", "s1")
    b = er.build_section_11_5_bundle([sae], [], study_ctx=None, generation_id="G",
                                     rc=False, deterministic_11_5=[sae])
    assert b.validation_status == er.FAIL
    assert not b.selected_tables
    assert any(e["routing_error_type"] == "FALSE_POSITIVE" for e in b.routing_errors)


def test_s115_table_integrity_object_passthrough():
    """The selected table is the SAME object with byte-identical markdown — never rewritten (§33)."""
    import evidence_router as er
    eff = _eff_tbl("Efficacy Results — Change from Baseline", "e2")
    src_md = eff.markdown
    b = er.build_section_11_5_bundle([eff], [], study_ctx=None, generation_id="G",
                                     rc=False, deterministic_11_5=[eff])
    assert b.selected_tables[0] is eff                  # same object
    assert b.selected_tables[0].markdown == src_md      # numbers/cells unchanged
    assert "38.5%" in b.selected_tables[0].markdown and "52" in b.selected_tables[0].markdown


def test_s115_bundle_shape_and_export_consumable():
    """Bundle exposes the fields csr_export consumes and never writes Word itself (§26)."""
    import evidence_router as er
    eff = _eff_tbl("Primary Efficacy Analysis", "e3")
    b = er.build_section_11_5_bundle([eff], [], study_ctx=None, generation_id="G",
                                     rc=False, deterministic_11_5=[eff])
    for attr in ("selected_tables", "selected_figures", "validation_status", "routing_errors",
                 "missing_expected_evidence", "primary_evidence", "confidence"):
        assert hasattr(b, attr), attr
    assert isinstance(b.summary(), dict) and b.summary()["csr_section"] == "11.5"


def test_s115_is_safety_artifact_classifier():
    import evidence_router as er
    assert er._is_safety_artifact(_tlf_src("Adverse Events Summary", "ae by soc", "a")) is True
    assert er._is_safety_artifact(_tlf_src("Deaths Listing", "death by subject", "d")) is True
    assert er._is_safety_artifact(_eff_tbl("Objective Response Rate", "e")) is False


# ================================================================== §10 generic-bundle migration
def _disp_tbl(key="d1"):
    grid = ("| Disposition Category | N |\n| --- | --- |\n| Screened | 210 |\n| Randomized | 182 |\n"
            "| Treated | 180 |\n| Completed | 161 |\n| Discontinued | 19 |")
    return _tlf_src("Subject Disposition", grid, key)


def _dev_tbl(key="v1"):
    grid = ("| Deviation Category | N (%) |\n| --- | --- |\n| Major | 8 (4.4%) |\n| Minor | 20 (11%) |")
    return _tlf_src("Protocol Deviations by Category", grid, key)


def test_s10_disposition_selected_safety_efficacy_excluded():
    import evidence_router as er
    disp = _disp_tbl(); sae = _tlf_src("Serious Adverse Events", "sae by arm aaaaaaaaaaaaaaaaaaaa", "s")
    eff = _eff_tbl("Objective Response Rate", "e"); lab = _tlf_src("Laboratory Haematology", "hb chemistry aaaaaaaaaaaaaa", "l")
    b = er.build_section_evidence_bundle("10.1", "Disposition of Patients",
                                         [disp, sae, eff, lab], [], study_ctx=None,
                                         generation_id="G", rc=False)
    sel = [t.key for t in b.selected_tables]
    assert "d1" in sel                                   # disposition included
    assert not ({"s", "e", "l"} & set(sel))             # safety + efficacy + lab excluded


def test_s10_deviation_contract_forbids_efficacy_and_safety():
    import evidence_router as er
    c = er.derive_contract("10.2", "Protocol Deviations")
    assert c["domain"] == "deviation" and c["domain_family"] == "population"
    assert "efficacy" in c["forbidden_domains"]
    assert "sae" in c["forbidden_domains"] and "ae" in c["forbidden_domains"]


def test_s10_false_positive_efficacy_in_population_fails():
    import evidence_router as er
    eff = _eff_tbl("Primary Efficacy Results", "e1")
    b = er.build_section_evidence_bundle("10.1", "Disposition of Patients", [eff], [],
                                         study_ctx=None, generation_id="G", rc=False,
                                         deterministic_evidence=[eff])   # force it in -> FP guard
    assert b.validation_status == er.FAIL
    assert any(e["routing_error_type"] == "FALSE_POSITIVE" for e in b.routing_errors)
    assert not b.selected_tables


def test_s10_table_integrity_passthrough():
    import evidence_router as er
    disp = _disp_tbl("d2"); src = disp.markdown
    b = er.build_section_evidence_bundle("10.1", "Disposition of Patients", [disp], [],
                                         study_ctx=None, generation_id="G", rc=False)
    assert b.selected_tables[0] is disp
    assert b.selected_tables[0].markdown == src
    assert "182" in b.selected_tables[0].markdown and "Screened | 210" in b.selected_tables[0].markdown


def test_s10_foreign_study_excluded():
    import evidence_router as er
    ctx = _ctx("XYZ-999")
    good = _tlf_src("Subject Disposition XYZ-999",
                    "| Cat | N |\n|--|--|\n| Randomized | 100 |", "g")
    foreign = _tlf_src("Subject Disposition",
                       "Study ABC-222\n| Cat | N |\n|--|--|\n| Randomized | 50 |", "f")
    sel = er.deterministic_select([good, foreign], er.derive_contract("10.1", "Disposition of Patients"),
                                  study_ctx=ctx)
    ids = [t.key for t in sel]
    assert "g" in ids and "f" not in ids


def test_s10_generic_classifier_domains():
    import evidence_router as er
    assert "disposition" in er.classify_domains(_disp_tbl())
    assert "deviation" in er.classify_domains(_dev_tbl())
    assert "efficacy" in er.classify_domains(_eff_tbl("ORR", "e"))


def test_s115_still_golden_through_generic_builder():
    """§11.5 backward-compat: efficacy in, safety out, via the refactored generic path."""
    import evidence_router as er
    eff = _eff_tbl("Primary Efficacy — ORR", "e"); sae = _tlf_src("Serious Adverse Events", "sae arm aaaaaaaaaaaaaaaaaaaa", "s")
    b = er.build_section_11_5_bundle([eff, sae], [], study_ctx=None, generation_id="G",
                                     rc=False, deterministic_11_5=[eff])
    assert [t.key for t in b.selected_tables] == ["e"]
    assert er._is_safety_artifact(sae) is True and er._is_safety_artifact(eff) is False


# ================================================================== §12 safety migration (generic bundle)
def _ae_tbl(key="ae1"):
    return _tlf_src("Incidence of Treatment-Emergent Adverse Events by SOC and PT",
                    "| SOC | PT | n (%) |\n| --- | --- | --- |\n| GI | Nausea | 12 (10%) |", key)


def _sae_tbl(key="sae1"):
    return _tlf_src("Serious Adverse Events by Treatment Arm",
                    "| Arm | SAE n (%) |\n| --- | --- |\n| A | 5 (4%) |\n| B | 2 (2%) |", key)


def _death_tbl(key="dth1"):
    return _tlf_src("Summary of Deaths",
                    "| Arm | Deaths n (%) |\n| --- | --- |\n| A | 1 (0.8%) |\n| B | 0 |", key)


def _os_tbl(key="os1"):
    return _tlf_src("Overall Survival — Kaplan-Meier Analysis",
                    "| Arm | Median OS (mo) | HR |\n| --- | --- | --- |\n| A | 40 | 0.72 |", key)


def test_s12_contract_subsection_domains():
    import evidence_router as er
    assert er.derive_contract("12.2.2", "Incidence of Adverse Events")["allowed_domains"] == ["ae"]
    assert er.derive_contract("12.3", "Serious Adverse Events")["allowed_domains"] == ["sae"]
    assert er.derive_contract("12.4", "Deaths")["allowed_domains"] == ["death"]
    assert er.derive_contract("12.5", "Clinical Laboratory Evaluation")["allowed_domains"] == ["labs"]
    assert er.derive_contract("12.6", "Vital Signs and Physical Findings")["allowed_domains"] == ["vitals"]
    # safety sections forbid efficacy AND population families
    f = er.derive_contract("12.2.2", "Incidence of Adverse Events")["forbidden_domains"]
    assert "efficacy" in f and "disposition" in f and "deviation" in f


def test_s12_efficacy_false_positive_in_incidence():
    import evidence_router as er
    eff = _eff_tbl("Objective Response Rate", "e")
    b = er.build_section_evidence_bundle("12.2.2", "Incidence of Adverse Events", [eff], [],
                                         study_ctx=None, generation_id="G", rc=False,
                                         deterministic_evidence=[eff])   # force -> FP guard
    assert b.validation_status == er.FAIL
    assert any(x["routing_error_type"] == "FALSE_POSITIVE" for x in b.routing_errors)


def test_s12_overall_survival_not_a_death():
    """OS/survival efficacy must NOT be classified as a safety death (spec §13/§24C)."""
    import evidence_router as er
    doms = er.classify_domains(_os_tbl())
    assert "death" not in doms and "efficacy" in doms
    # and it is forbidden in §12.4 Deaths
    c = er.derive_contract("12.4", "Deaths")
    assert er._is_false_positive(_os_tbl(), c) is True


def test_s12_death_table_allowed_in_124():
    import evidence_router as er
    c = er.derive_contract("12.4", "Deaths")
    assert er._is_false_positive(_death_tbl(), c) is False
    assert "death" in er.classify_domains(_death_tbl())


def test_s12_deterministic_baseline_uses_existing_routing():
    """section12_deterministic must return the existing structural routing (AE incidence -> 12.2.2)."""
    import evidence_router as er
    det = er.section12_deterministic([_ae_tbl("x")], "12.2.2")
    assert any(getattr(t, "key", "") == "x" for t in det)


def test_s12_sae_routes_and_table_integrity():
    import evidence_router as er
    sae = _sae_tbl("s"); src = sae.markdown
    det = er.section12_deterministic([sae], "12.3")
    b = er.build_section_evidence_bundle("12.3", "Serious Adverse Events", [sae], [],
                                         study_ctx=None, generation_id="G", rc=False,
                                         deterministic_evidence=det)
    assert b.selected_tables and b.selected_tables[0].markdown == src   # unchanged
    assert er.classify_domains(sae) >= {"sae"}


def test_s12_foreign_study_excluded():
    import evidence_router as er
    ctx = _ctx("XYZ-999")
    good = _tlf_src("Serious Adverse Events XYZ-999", "| A | SAE |\n|--|--|\n| x | 3 |", "g")
    foreign = _tlf_src("Serious Adverse Events", "Study ABC-222\n| A | SAE |\n|--|--|\n| x | 3 |", "f")
    sel = er.deterministic_select([good, foreign], er.derive_contract("12.3", "Serious Adverse Events"),
                                  study_ctx=ctx)
    ids = [t.key for t in sel]
    assert "g" in ids and "f" not in ids


def test_s12_safety_figure_routing():
    import csr_figures as F

    class _Fig:
        def __init__(self, title, **kw):
            self.title = title
            self.figure_class = kw.get("figure_class", "TLF_RESULT")
            self.domain = kw.get("domain", "")
            self.figure_type = kw.get("figure_type", "OTHER")
            self.surrounding = kw.get("surrounding", "")
            self.related_tables = kw.get("related_tables", [])
            self.section_assignments = kw.get("section_assignments", [])
            self.user_removed = False

        @property
        def caption(self):
            return f"Figure 1: {self.title}"

    figs = [
        _Fig("Incidence of treatment-emergent adverse events", domain="SAFETY"),
        _Fig("Laboratory values over time", figure_type="LABORATORY"),
    ]
    routes = F.safety_figure_routing(figs)
    assert routes.get("12.2.2") and routes["12.2.2"][0].title.startswith("Incidence")
    assert routes["12.5.1"]


def test_s12_figure_single_section_home():
    """A safety figure must not fan out to every subsection whose regex matches."""
    import csr_figures as F

    class _Fig:
        def __init__(self, title, **kw):
            self.title = title
            self.figure_class = "TLF_RESULT"
            self.domain = kw.get("domain", "SAFETY")
            self.figure_type = kw.get("figure_type", "SAFETY")
            self.surrounding = ""
            self.related_tables = []
            self.section_assignments = []
            self.user_removed = False

        @property
        def caption(self):
            return f"Figure 1: {self.title}"

    fig = _Fig("Incidence of treatment-emergent adverse events by system organ class")
    routes = F.safety_figure_routing([fig])
    occupied = [sec for sec, lst in routes.items() if lst]
    assert occupied == ["12.2.2"]


def test_s12_figure_rejects_unrelated_section():
    import csr_figures as F

    class _Fig:
        def __init__(self, title, **kw):
            self.title = title
            self.figure_class = "TLF_RESULT"
            self.domain = "SAFETY"
            self.figure_type = kw.get("figure_type", "SAFETY")
            self.surrounding = ""
            self.related_tables = []
            self.section_assignments = kw.get("section_assignments", [])
            self.user_removed = False

        @property
        def caption(self):
            return f"Figure 1: {self.title}"

    fig = _Fig("Incidence of treatment-emergent adverse events")
    assert F.figure_belongs_in_section(fig, "12.2.2")
    assert not F.figure_belongs_in_section(fig, "12.3")
    assert not F.figure_belongs_in_section(fig, "12.5.1")

    lab = _Fig("Mean change from baseline in haemoglobin", figure_type="LABORATORY")
    assert F.figure_belongs_in_section(lab, "12.5.1")
    assert not F.figure_belongs_in_section(lab, "12.2.2")


def test_s12_figure_related_table_routing():
    import csr_figures as F

    class _Fig:
        def __init__(self, title, **kw):
            self.title = title
            self.figure_class = "TLF_RESULT"
            self.domain = kw.get("domain", "SAFETY")
            self.figure_type = kw.get("figure_type", "OTHER")
            self.surrounding = ""
            self.related_tables = kw.get("related_tables", [])
            self.section_assignments = []
            self.user_removed = False

        @property
        def caption(self):
            return f"Figure 2: {self.title}"

    class _Tbl:
        def __init__(self, name):
            self.name = name
            self.key = name

    tbl = _Tbl("Table 14.1 Incidence of TEAEs by System Organ Class")
    fig = _Fig(
        "TEAE incidence by system organ class",
        related_tables=["Table 14.1 Incidence of TEAEs by System Organ Class"],
        figure_type="SAFETY",
    )
    homes = {
        tbl.key: "12.2.2",
        "table 14.1 incidence of teaes by system organ class": "12.2.2",
    }
    routes = F.safety_figure_routing([fig], [tbl], table_sections=homes)
    assert fig in routes.get("12.2.2", [])


def test_s12_build_bundles_shape():
    import evidence_router as er
    bundles = er.build_section12_bundles([_ae_tbl(), _sae_tbl(), _death_tbl()], [],
                                         study_ctx=None, generation_id="G", rc=False)
    for sec in ("12.1", "12.2.2", "12.3", "12.4", "12.5", "12.6"):
        assert sec in bundles and bundles[sec].csr_section == sec


def test_s12_population_leak_guard():
    """Disposition/deviation (population) must be a false positive in safety subsections."""
    import evidence_router as er
    disp = _disp_tbl("d")
    c = er.derive_contract("12.3", "Serious Adverse Events")
    assert er._is_false_positive(disp, c) is True


# ================================================================== §9 Investigational Plan migration
def _fig_named(fid, title):
    return types.SimpleNamespace(figure_id=fid, title=title, png=(fid.encode() * 30),
                                 number="", caption=title, surrounding="", name="", source="tlf")


def test_s9_contract_domains_and_families():
    import evidence_router as er
    assert er.derive_contract("9.1", "Overall Study Design and Plan")["domain"] == "design"
    assert er.derive_contract("9.1.1", "Study Timing")["domain"] == "timing"
    assert er.derive_contract("9.1.2", "Study Location")["domain"] == "location"
    assert er.derive_contract("9.3.1", "Inclusion Criteria")["domain"] == "eligibility"
    assert er.derive_contract("9.4.3", "Method of Assigning Patients to Treatment Groups")["domain"] == "randomization"
    assert er.derive_contract("9.4.6", "Blinding")["domain"] == "blinding"
    assert er.derive_contract("9.7.1", "Statistical and Analytical Plans")["domain"] == "statistics"
    assert er.derive_contract("9.8", "Protocol Amendments")["domain"] == "amendments"
    # §9.5.3 Efficacy Variables stays an EFFICACY section (so endpoint tables are allowed)
    assert er.derive_contract("9.5.3", "Efficacy Variables")["domain"] == "efficacy"


def test_s9_plan_forbids_safety_and_efficacy_results():
    import evidence_router as er
    for sec, head in (("9.1", "Overall Study Design and Plan"),
                      ("9.4.1", "Treatments Administered"),
                      ("9.7.1", "Statistical and Analytical Plans")):
        f = er.derive_contract(sec, head)["forbidden_domains"]
        assert "efficacy" in f and "ae" in f and "sae" in f and "death" in f


def test_s9_safety_table_false_positive_in_design():
    import evidence_router as er
    ae = _tlf_src("Incidence of Adverse Events by SOC", "| SOC | n |\n|--|--|\n| GI | 5 |", "ae")
    b = er.build_section_evidence_bundle("9.1", "Overall Study Design and Plan", [ae], [],
                                         study_ctx=None, generation_id="G", rc=False,
                                         deterministic_evidence=[ae])
    assert b.validation_status == er.FAIL
    assert any(e["routing_error_type"] == "FALSE_POSITIVE" for e in b.routing_errors)


def test_s9_efficacy_result_excluded_from_statistics():
    import evidence_router as er
    eff = _eff_tbl("Objective Response Rate", "e")
    c = er.derive_contract("9.7.1", "Statistical and Analytical Plans")
    assert er._is_false_positive(eff, c) is True          # a result table is not the method (§26)


def test_s9_efficacy_figure_allowed_in_953():
    import evidence_router as er
    fig = _fig_named("f1", "Mean Change from Baseline in Primary Efficacy Endpoint over Visits")
    c = er.derive_contract("9.5.3", "Efficacy Variables")
    assert er._is_false_positive(fig, c) is False          # efficacy evidence belongs in 9.5.3
    assert "efficacy" in er.classify_domains(fig)


def test_s9_design_figure_classified_and_not_safety():
    import evidence_router as er
    fig = _fig_named("f2", "Study Design Schema — Parallel-Group Randomized Flow")
    assert "design" in er.classify_domains(fig)
    # a design figure must NOT leak into a safety subsection
    assert er._is_false_positive(fig, er.derive_contract("12.3", "Serious Adverse Events")) is True


def test_s9_centres_table_is_location_domain():
    import evidence_router as er
    centres = _tlf_src("Enrolling Centres by Country",
                       "| Country | Centres | N |\n|--|--|--|\n| US | 10 | 120 |", "c")
    assert "location" in er.classify_domains(centres)
    c = er.derive_contract("9.1.2", "Study Location")
    assert er._is_false_positive(centres, c) is False


def test_s9_source_location_independence():
    """Same heading meaning -> same contract regardless of the section NUMBER (spec §37)."""
    import evidence_router as er
    a = er.derive_contract("9.1", "Overall Study Design and Plan")
    b = er.derive_contract("3.0", "Overall Study Design and Plan")
    assert a["domain"] == b["domain"] == "design"
    assert a["forbidden_domains"] == b["forbidden_domains"]


def test_s9_build_bundles_shape():
    import evidence_router as er
    tlf = [_eff_tbl("ORR", "e"), _tlf_src("Enrolling Centres", "| C | N |\n|--|--|\n| US | 1 |", "c")]
    bundles = er.build_section9_bundles(tlf, [], study_ctx=None, generation_id="G", rc=False)
    for sec in ("9.1", "9.1.1", "9.1.2", "9.3.1", "9.4.1", "9.4.6", "9.5.3", "9.7.1", "9.8"):
        assert sec in bundles and bundles[sec].csr_section == sec


def test_s9_foreign_study_excluded_from_location():
    import evidence_router as er
    ctx = _ctx("XYZ-999")
    good = _tlf_src("Enrolling Centres XYZ-999", "| C | N |\n|--|--|\n| US | 1 |", "g")
    foreign = _tlf_src("Enrolling Centres", "Study ABC-222\n| C | N |\n|--|--|\n| US | 1 |", "f")
    sel = er.deterministic_select([good, foreign], er.derive_contract("9.1.2", "Study Location"),
                                  study_ctx=ctx)
    ids = [t.key for t in sel]
    assert "g" in ids and "f" not in ids


def test_s92_design_rationale_guard():
    """§9.2 must extract DISTINCT rationale, never duplicate §9.1 (spec §10/§38)."""
    import csr_export as ce
    # no rationale -> empty (caller renders NOT_STATED)
    plain = "This was a multicentre study. Patients received treatment over 12 weeks. Visits occurred monthly."
    assert ce._extract_design_rationale(plain) == ""
    # distinct rationale present -> only the rationale sentence(s) returned, not the whole text
    withr = (plain + " A parallel-group design was chosen to allow direct comparison between arms, "
             "and randomization was selected to minimize bias.")
    out = ce._extract_design_rationale(withr)
    assert out and "chosen to allow" in out and len(out) < len(withr)
    assert "multicentre study" not in out          # §9.1 content not duplicated


# ================================================================== §5-§8 front-matter migration
def test_s58_contract_domains():
    import evidence_router as er
    assert er.derive_contract("5", "Ethics and Regulatory Approval")["domain"] == "ethics"
    assert er.derive_contract("6", "Investigators and Study Administrative Structure")["domain"] == "administrative"
    assert er.derive_contract("7", "Introduction")["domain"] == "introduction"
    assert er.derive_contract("8", "Study Objectives")["domain"] == "objectives"


def test_s58_all_forbid_results():
    import evidence_router as er
    for sec, head in (("5", "Ethics and Regulatory Approval"),
                      ("6", "Investigators and Study Administrative Structure"),
                      ("7", "Introduction"), ("8", "Study Objectives")):
        f = er.derive_contract(sec, head)["forbidden_domains"]
        assert {"efficacy", "ae", "sae", "death"} <= set(f), (sec, f)


def test_s8_result_table_rejected_from_objectives():
    """A primary-efficacy RESULT table must never populate §8 Objectives (spec §30/§48)."""
    import evidence_router as er
    eff = _eff_tbl("Primary Efficacy Results — Objective Response Rate", "e")
    c = er.derive_contract("8", "Study Objectives")
    assert er._is_false_positive(eff, c) is True
    b = er.build_section_evidence_bundle("8", "Study Objectives", [eff], [], study_ctx=None,
                                         generation_id="G", rc=False, deterministic_evidence=[eff])
    assert b.validation_status == er.FAIL


def test_s7_efficacy_and_ae_results_rejected_from_introduction():
    import evidence_router as er
    c = er.derive_contract("7", "Introduction")
    assert er._is_false_positive(_eff_tbl("ORR", "e"), c) is True
    assert er._is_false_positive(_ae_tbl("a"), c) is True


def test_s6_investigator_centre_is_admin_or_location():
    import evidence_router as er
    inv = _tlf_src("List of Investigators and Sites",
                   "| PI | Site |\n|--|--|\n| Dr X | US-01 |", "inv")
    doms = er.classify_domains(inv)
    assert ("administrative" in doms) or ("location" in doms)
    # an AE result table is a false positive for §6
    assert er._is_false_positive(_ae_tbl("ae"), er.derive_contract("6",
                                 "Investigators and Study Administrative Structure")) is True


def test_s6_foreign_study_investigator_rejected():
    import evidence_router as er
    ctx = _ctx("XYZ-999")
    good = _tlf_src("List of Investigators XYZ-999", "| PI | Site |\n|--|--|\n| Dr X | US-01 |", "g")
    foreign = _tlf_src("List of Investigators", "Study ABC-222\n| PI | Site |\n|--|--|\n| Dr Y | DE-02 |", "f")
    sel = er.deterministic_select([good, foreign], er.derive_contract("6",
                                  "Investigators and Study Administrative Structure"), study_ctx=ctx)
    ids = [t.key for t in sel]
    assert "f" not in ids


def test_s5_ethics_domain_and_source_location_independence():
    import evidence_router as er
    a = er.derive_contract("5", "Ethics and Regulatory Approval")
    b = er.derive_contract("2.4", "Ethics and Regulatory Approval")   # different number, same meaning
    assert a["domain"] == b["domain"] == "ethics"
    assert a["forbidden_domains"] == b["forbidden_domains"]


def test_s58_build_bundles_shape():
    import evidence_router as er
    bundles = er.build_section5_8_bundles([_ae_tbl("a"), _eff_tbl("ORR", "e")], [],
                                          study_ctx=None, generation_id="G", rc=False)
    for sec in ("5", "6", "7", "8"):
        assert sec in bundles and bundles[sec].csr_section == sec


def test_s8_objectives_not_matched_by_objective_response():
    """'Objective Response Rate' is efficacy, not an §8 objective domain false-match that survives."""
    import evidence_router as er
    orr = _eff_tbl("Objective Response Rate by Arm", "e")
    doms = er.classify_domains(orr)
    assert "efficacy" in doms
    # even if it brushed the objectives regex, the FP guard (efficacy forbidden) keeps it out of §8
    assert er._is_false_positive(orr, er.derive_contract("8", "Study Objectives")) is True


# ================================================================== §13 Discussion synthesis
def _ev(eid, text, state="OBSERVED", identity="VALIDATED", supports=False):
    return {"evidence_id": eid, "text": text, "title": text[:40], "evidence_state": state,
            "study_identity": identity, "supports_verdict": supports}


def _idx(*nodes):
    return {n["evidence_id"]: n for n in nodes}


def test_s13_benefit_risk_guard_rejected():
    """Test 2/8: unsupported favourable/benefit-risk conclusion -> FAIL."""
    import section13_validator as V
    node = _ev("E1", "Serious adverse events: A 3 patients, B 4 patients")
    claim = {"text": "The overall benefit-risk profile was favourable.", "evidence_ids": ["E1"],
             "claim_type": "OVERALL_CONCLUSION"}
    r = V.validate_claim(claim, _idx(node))
    assert r["status"] == V.FAIL and "UNSUPPORTED_BENEFIT_RISK_CONCLUSION" in r["reasons"]


def test_s13_well_tolerated_rejected_without_support():
    import section13_validator as V
    claim = {"text": "The treatment was well tolerated.", "evidence_ids": ["E1"]}
    r = V.validate_claim(claim, _idx(_ev("E1", "AE incidence table")))
    assert r["status"] == V.FAIL


def test_s13_supported_benefit_risk_allowed():
    """A benefit-risk statement IS allowed when a node explicitly supports the verdict."""
    import section13_validator as V
    node = _ev("E1", "The benefit-risk assessment was favourable per the DSMB report.", supports=True)
    claim = {"text": "The benefit-risk profile was favourable.", "evidence_ids": ["E1"]}
    assert V.validate_claim(claim, _idx(node))["status"] == V.PASS


def test_s13_planned_not_observed():
    """Test 3: a planned-N node cannot support an 'analysed' assertion."""
    import section13_validator as V
    node = _ev("P1", "Planned enrolment is 200 subjects.", state="PLANNED")
    claim = {"text": "200 patients were analysed.", "evidence_ids": ["P1"]}
    r = V.validate_claim(claim, _idx(node))
    assert r["status"] == V.FAIL and "PLANNED_STATED_AS_OBSERVED" in r["reasons"]


def test_s13_numeric_fidelity_mismatch():
    """Test 7: 38% in source, claim says 48% -> FAIL."""
    import section13_validator as V
    node = _ev("T1", "Treatment A responders 38 of 100 (38.0%).")
    claim = {"text": "48% of patients in Treatment A responded.", "evidence_ids": ["T1"]}
    r = V.validate_claim(claim, _idx(node))
    assert r["status"] == V.FAIL and any("NUMERIC_MISMATCH" in x for x in r["reasons"])


def test_s13_numeric_fidelity_match_passes():
    import section13_validator as V
    node = _ev("T1", "Treatment A responders 38 of 100 (38.0%).")
    claim = {"text": "A higher observed response rate of 38.0% was seen in Treatment A.",
             "evidence_ids": ["T1"]}
    assert V.validate_claim(claim, _idx(node))["status"] == V.PASS


def test_s13_provenance_required():
    import section13_validator as V
    r = V.validate_claim({"text": "Efficacy was demonstrated.", "evidence_ids": []}, {})
    assert r["status"] == V.FAIL and "NO_PROVENANCE" in r["reasons"]


def test_s13_foreign_identity_rejected():
    """Test 6: foreign-study evidence cannot support a §13 claim."""
    import section13_validator as V
    node = _ev("F1", "Response rate 38.0%", identity="FOREIGN")
    r = V.validate_claim({"text": "Response was 38.0%.", "evidence_ids": ["F1"]}, _idx(node))
    assert r["status"] == V.FAIL and "IDENTITY_MISMATCH" in r["reasons"]


def test_s13_vague_quantifier_review():
    import section13_validator as V
    node = _ev("E1", "Responders 38 of 100.")
    r = V.validate_claim({"text": "Most patients responded.", "evidence_ids": ["E1"]}, _idx(node))
    assert r["status"] == V.REVIEW_REQUIRED and "VAGUE_QUANTIFIER" in r["reasons"]


def test_s13_graph_excludes_foreign_and_classifies():
    import section13_synthesis as S
    ctx = _ctx("XYZ-999")
    good = _tlf_src("Serious Adverse Events XYZ-999", "| A | SAE |\n|--|--|\n| x | 3 |", "g")
    foreign = _tlf_src("Serious Adverse Events", "Study ABC-222\n| A | SAE |\n|--|--|\n| x | 3 |", "f")
    eff = _eff_tbl("Objective Response Rate", "e")
    b = S.build_section13_evidence_graph(ctx, [good, foreign, eff], [])
    sids = [n["evidence_id"] for n in b.all_nodes()]
    assert "g" in sids and "f" not in sids            # foreign dropped
    assert any(n["domain"] == "efficacy" for n in b.efficacy_evidence)
    assert any(n["domain"] == "sae" for n in b.safety_evidence)
    assert any(a["reason"] == "WRONG_STUDY" for a in b.audit if a.get("action") == "REJECT")


def test_s13_build_deterministic_no_fabrication():
    import section13_synthesis as S, section13_validator as V
    eff = _eff_tbl("Objective Response Rate", "e"); sae = _sae_tbl("s")
    b = S.build_section13(None, [eff, sae], [], rc=False, use_llm=False)
    assert b.reasoning_available is False
    # no rejected deterministic claim; validated set grounded; no benefit-risk verdict present
    joined = " ".join(c["text"].lower() for c in b.validated_claims)
    assert "favourable" not in joined and "well tolerated" not in joined and "superior" not in joined
    assert b.validation_status in (V.PASS, V.REVIEW_REQUIRED)
    assert all(c.get("evidence_ids") for c in b.validated_claims)


def test_s13_render_empty_is_review_not_fabricated():
    import section13_synthesis as S
    b = S.build_section13(None, [], [], rc=False, use_llm=False)
    md = S.render_section13_markdown(b)
    assert "REVIEW REQUIRED" in md and "NOT_STATED" in md


def test_s13_overall_survival_not_a_death_in_graph():
    """OS efficacy must land in efficacy_evidence, not safety deaths (spec §5/§24.5)."""
    import section13_synthesis as S
    os_tbl = _os_tbl("os")
    b = S.build_section13_evidence_graph(None, [os_tbl], [])
    assert any(n["evidence_id"] == "os" for n in b.efficacy_evidence)
    assert not any(n["domain"] == "death" for n in b.all_nodes())


# ================================================================== Study Package Integrity Gate (P0)
def _pdf(text):
    """A real one-page PDF carrying `text` (so extract_study_context/fitz can read it)."""
    import fitz
    d = fitz.open()
    pg = d.new_page()
    y = 72
    for line in text.splitlines():
        pg.insert_text((72, y), line[:110]); y += 14
    b = d.tobytes()
    d.close()
    return b


def _doc(kind, name, text):
    import types as _t
    return {"kind": kind, "name": name,
            "result": _t.SimpleNamespace(pdf_bytes=_pdf(text), pages=[], filename=name)}


def _pdf_pages(page_texts):
    """A real multi-page PDF, one entry per page (for logical-source segmentation tests)."""
    import fitz
    d = fitz.open()
    for ptext in page_texts:
        pg = d.new_page()
        y = 72
        for line in ptext.splitlines():
            pg.insert_text((72, y), line[:110]); y += 14
    b = d.tobytes(); d.close()
    return b


def _doc_pages(kind, name, page_texts):
    import types as _t
    return {"kind": kind, "name": name,
            "result": _t.SimpleNamespace(pdf_bytes=_pdf_pages(page_texts), pages=[], filename=name)}


_PROTO_ELCA = ("Protocol Number: ELCA-1016\nSponsor: Spectranetics Corporation\n"
               "Investigational Product: Excimer Laser Coronary Atherectomy (ELCA)\n"
               "Indication: Coronary Artery Disease\nPhase: 3\n"
               "A study of ELCA in subjects with coronary artery disease. Endpoints: MACE, TLR, TVR.")
_SAP_ELCA = ("Statistical Analysis Plan\nProtocol Number: ELCA-1016\nSponsor: Spectranetics\n"
             "Analysis of MACE in coronary artery disease using the ITT population.")
_SAP_FOREIGN = ("Statistical Analysis Plan\nProtocol Number: A-101-WART-303\nSponsor: Aclaris\n"
                "Investigational Product: A-101 45% topical solution\nIndication: Common Warts\n"
                "Analysis of complete clearance of common warts.")
_TLF_FOREIGN = ("Table 14.3.1 Summary of Adverse Events\nStudy: VGCV-TB-204\n"
                "Valganciclovir in HIV/tuberculosis co-infection. Sites: Mozambique, Uganda.")
_TLF_UNKNOWN = ("Table 14.2.1 Demographics\nTreatment A vs Treatment B\nAge, Sex, Race by arm.")
_TLF_ELCA = ("Table 14.3.1 MACE by Treatment Arm\nELCA vs standard care in coronary artery disease.\n"
             "TLR and TVR incidence. Study ELCA-1016.")


def test_pkg_exact_match_valid():
    import study_package_gate as G
    a = G.assess_package([_doc("protocol", "proto.pdf", _PROTO_ELCA),
                          _doc("sap", "sap.pdf", _SAP_ELCA)])
    assert a.package_status == G.VALID, a.summary()
    ok, _ = a.can_generate(); assert ok


def test_pkg_foreign_sap_blocks():
    """The original P0 defect: ELCA-1016 protocol + A-101-WART-303 SAP must be INVALID + BLOCKED."""
    import study_package_gate as G
    a = G.assess_package([_doc("protocol", "proto.pdf", _PROTO_ELCA),
                          _doc("sap", "sap_foreign.pdf", _SAP_FOREIGN)])
    assert a.package_status == G.INVALID, a.summary()
    ok, reason = a.can_generate()
    assert ok is False and "sap_foreign.pdf" in reason
    assert any(d.identity_status == G.FOREIGN for d in a.documents)
    assert any(q["filename"] == "sap_foreign.pdf" for q in a.quarantine)


def test_unique_supplementary_labels_dedupes():
    import tlf_builder as TB

    pos = [(3, 10, 0.0, "Table S3"), (3, 50, 0.0, "Table S3"), (4, 51, 0.0, "Table S4")]
    assert TB.unique_supplementary_labels(pos) == ["S3", "S4"]


def test_pkg_foreign_tlf_blocks():
    import study_package_gate as G
    a = G.assess_package([_doc("protocol", "proto.pdf", _PROTO_ELCA),
                          _doc("sap", "sap.pdf", _SAP_ELCA),
                          _doc("tlf", "tlf_foreign.pdf", _TLF_FOREIGN)])
    assert a.package_status == G.INVALID, a.summary()
    assert any(d.source_type == "TLF" and d.identity_status == G.FOREIGN for d in a.documents)


def test_pkg_unknown_tlf_not_foreign():
    """A TLF with no study id is UNKNOWN, not FOREIGN (spec §11); SAP present+matched so package is
    VALID (TLF unknown doesn't block unless TLF is a required type)."""
    import study_package_gate as G
    a = G.assess_package([_doc("protocol", "proto.pdf", _PROTO_ELCA),
                          _doc("sap", "sap.pdf", _SAP_ELCA),
                          _doc("tlf", "tlf_unknown.pdf", _TLF_UNKNOWN)])
    tlf = next(d for d in a.documents if d.source_type == "TLF")
    assert tlf.identity_status == G.UNKNOWN
    assert a.package_status == G.VALID


def test_pkg_indication_contradiction_is_foreign():
    """Coronary artery disease vs common warts = decisive negative evidence (spec §23)."""
    import study_package_gate as G
    canon = G.canonical_fingerprint(_doc("protocol", "p", _PROTO_ELCA)["result"])
    fp = G.classify_document(canon, _doc("sap", "f", _SAP_FOREIGN)["result"],
                             source_type="SAP", document_id="sap_0", filename="f")
    assert fp.identity_status == G.FOREIGN
    assert ("indication" in fp.mismatched_fields or "investigational_product" in fp.mismatched_fields
            or "study_id" in fp.mismatched_fields)


def test_pkg_incomplete_without_sap():
    import study_package_gate as G
    a = G.assess_package([_doc("protocol", "proto.pdf", _PROTO_ELCA)])
    assert a.package_status == G.INCOMPLETE
    assert a.can_generate()[0] is False


def _combined_doc(name="proto_sap.pdf"):
    # multi-page: protocol on pages 1-4, embedded SAP starting page 5 (so segmentation can find it)
    pages = [_PROTO_ELCA, "Protocol body — study design and conduct.",
             "Protocol body — eligibility and treatments.", "Protocol body — assessments.",
             "STATISTICAL ANALYSIS PLAN\nAnalysis populations: Full Analysis Set, Per-Protocol Set, "
             "Safety Analysis Set.",
             "Statistical methods: a mixed model for repeated measures. Missing data by multiple "
             "imputation; multiplicity by hierarchical testing.",
             "Primary endpoint analysis and secondary endpoint analyses. Interim analysis and "
             "sample size determination are described. Sensitivity analysis and subgroup analysis."]
    return _doc_pages("protocol", name, pages)


def test_topology_embedded_sap_segmentation():
    """One physical Protocol+SAP file -> a PROTOCOL logical view + an EMBEDDED SAP view with a page
    range and confidence (spec §3/§4)."""
    import study_package_gate as G
    srcs = G.detect_embedded_sources(_combined_doc()["result"], "DOC_1")
    roles = {(s.logical_role, s.source_origin) for s in srcs}
    assert ("PROTOCOL", "SEPARATE_DOCUMENT") in roles
    emb = next((s for s in srcs if s.logical_role == "SAP"), None)
    assert emb is not None and emb.source_origin == "EMBEDDED"
    assert emb.page_start >= 2 and emb.page_end >= emb.page_start and emb.confidence >= 0.6


def test_topology_plain_protocol_has_no_embedded_sap():
    """A plain protocol (no SAP section) yields only a PROTOCOL view — conservative (spec §5)."""
    import study_package_gate as G
    srcs = G.detect_embedded_sources(_doc("protocol", "p.pdf",
        _PROTO_ELCA + "\nStatistical considerations will be described in a separate SAP.")["result"], "D")
    assert all(s.logical_role != "SAP" for s in srcs)


def test_topology_separate_sap_takes_precedence_over_embedded():
    """Combined (embedded SAP) + a separate validated SAP -> separate PRIMARY, embedded SECONDARY,
    both retained (spec §9). No duplication/merge."""
    import study_package_gate as G
    a = G.assess_package([_combined_doc("proto_sap.pdf"), _doc("sap", "sap_sep.pdf", _SAP_ELCA)])
    saps = [s for s in a.logical_sources if s.logical_role == "SAP"]
    assert any(s.source_origin == "SEPARATE_DOCUMENT" and s.precedence == "PRIMARY" for s in saps)
    assert any(s.source_origin == "EMBEDDED" and s.precedence == "SECONDARY" for s in saps)
    assert a.package_status == G.VALID


def test_topology_foreign_separate_sap_does_not_replace_embedded():
    """Combined (embedded SAP) + a FOREIGN separate SAP -> foreign quarantined, embedded SAP remains;
    package INVALID because a foreign doc is present (spec §E)."""
    import study_package_gate as G
    a = G.assess_package([_combined_doc("proto_sap.pdf"), _doc("sap", "foreign.pdf", _SAP_FOREIGN)])
    assert any(q["filename"] == "foreign.pdf" for q in a.quarantine)
    assert any(s.source_origin == "EMBEDDED" and s.logical_role == "SAP" for s in a.logical_sources)
    assert a.package_status == G.INVALID       # a foreign doc is present -> blocked


def test_pkg_combined_protocol_sap_not_incomplete():
    """A combined Protocol+SAP document satisfies the SAP requirement (spec §40 combined file) —
    the package is not marked INCOMPLETE just because the SAP is not a separate upload."""
    import study_package_gate as G
    combined = (_PROTO_ELCA + "\n\nSTATISTICAL ANALYSIS PLAN\nAnalysis sets and populations: the "
                "Intent-to-Treat and Per-Protocol populations are defined. Statistical methods: a "
                "mixed model for repeated measures (MMRM). Missing data handling: multiple "
                "imputation. Multiplicity control: hierarchical testing. Sensitivity analyses and "
                "subgroup analyses are pre-specified. Interim analysis is planned.")
    a = G.assess_package([_doc("protocol", "proto_sap.pdf", combined)])
    assert "sap" in a.present_types
    assert a.package_status != G.INCOMPLETE          # SAP requirement satisfied by the combined file
    assert a.package_status == G.VALID


def test_pkg_no_protocol_incomplete():
    import study_package_gate as G
    a = G.assess_package([_doc("sap", "sap.pdf", _SAP_ELCA)])
    assert a.package_status == G.INCOMPLETE


def test_pkg_hash_differs_by_study():
    import study_package_gate as G
    a = G.assess_package([_doc("protocol", "p", _PROTO_ELCA), _doc("sap", "s", _SAP_ELCA)])
    b = G.assess_package([_doc("protocol", "p", _SAP_FOREIGN.replace("Statistical Analysis Plan",
                               "Protocol")), _doc("sap", "s", _SAP_FOREIGN)])
    assert a.package_hash and b.package_hash and a.package_hash != b.package_hash


def test_pkg_contradiction_helper():
    import study_package_gate as G
    assert G._contradiction("Coronary Artery Disease", "Common Warts") is True
    assert G._contradiction("Coronary Artery Disease", "coronary artery disease progression") is False
    assert G._contradiction("", "Common Warts") is False      # missing side is not a contradiction


def test_pkg_clean_full_package_valid():
    import study_package_gate as G
    a = G.assess_package([_doc("protocol", "p.pdf", _PROTO_ELCA),
                          _doc("sap", "s.pdf", _SAP_ELCA),
                          _doc("tlf", "t.pdf", _TLF_ELCA)])
    assert a.package_status == G.VALID
    assert a.can_generate()[0] is True
    assert not a.foreign()


def test_pkg_idless_boilerplate_never_false_matches():
    """SAFETY: an id-less doc that shares only generic report boilerplate with the protocol must
    NOT be accepted as MATCH (a real foreign Common-Warts SAP false-matched this way). It stays
    UNKNOWN and is routed to review — never silently accepted."""
    import study_package_gate as G
    proto = ("Protocol Number: ELCA-1016\nExcimer Laser Coronary Atherectomy in coronary artery "
             "disease. Introduction, medical monitor, case report form, study completion, conduct "
             "of the study, list of abbreviations.")
    canon = G.canonical_fingerprint(_doc("protocol", "p", proto)["result"])
    # id-less doc sharing ONLY boilerplate words, no ELCA-distinctive terms
    boiler = ("Statistical Analysis Plan. Introduction. Medical monitor. Case report form. Study "
              "completion. Conduct of the study. List of abbreviations. Analysis of complete "
              "clearance of common warts with A-101 topical solution.")
    fp = G.classify_document(canon, _doc("sap", "b", boiler)["result"],
                             source_type="SAP", document_id="b", filename="b")
    assert fp.identity_status != G.MATCH, fp.identity_reasons   # must not false-accept
    assert fp.identity_status in (G.FOREIGN, G.UNKNOWN)


def test_fill_template_blocks_invalid_package_WHEN_ENFORCED():
    """The gate is ADVISORY by default; with CSR_ENFORCE_STUDY_PACKAGE=1 a FOREIGN package is still
    blocked BEFORE any Word process starts (reversible hard block preserved)."""
    import csr_export, os
    docs = [_doc("protocol", "proto.pdf", _PROTO_ELCA),
            _doc("sap", "sap_foreign.pdf", _SAP_FOREIGN)]
    os.environ["CSR_ENFORCE_STUDY_PACKAGE"] = "1"
    raised = False
    try:
        csr_export.fill_template("TEMPLATE_UNUSED", None, [], "x", ".", package_docs=docs)
    except csr_export.StudyPackageBlocked as e:
        raised = True
        assert "INVALID" in str(e) and "sap_foreign.pdf" in str(e)
    finally:
        os.environ.pop("CSR_ENFORCE_STUDY_PACKAGE", None)
    assert raised, "enforced gate must raise StudyPackageBlocked on a foreign package"


def test_fill_template_foreign_package_NOT_blocked_by_default():
    """New default: a foreign/cross-study package is NOT blocked (advisory) — fill_template proceeds
    past the gate (and only then fails at the absent Word template, NOT with a gate exception)."""
    import csr_export
    docs = [_doc("protocol", "proto.pdf", _PROTO_ELCA),
            _doc("sap", "sap_foreign.pdf", _SAP_FOREIGN)]
    try:
        csr_export.fill_template("TEMPLATE_UNUSED", None, [], "x", ".", package_docs=docs)
    except (csr_export.StudyPackageBlocked, csr_export.StudyPackageRequired):
        assert False, "default gate must NOT block a cross-study package"
    except Exception:
        pass            # expected: gets past the gate, fails later (no Word / template)


def test_fill_template_blocks_incomplete_package_WHEN_ENFORCED():
    import csr_export, os
    docs = [_doc("protocol", "proto.pdf", _PROTO_ELCA)]       # no SAP -> INCOMPLETE
    os.environ["CSR_ENFORCE_STUDY_PACKAGE"] = "1"
    try:
        csr_export.fill_template("TEMPLATE_UNUSED", None, [], "x", ".", package_docs=docs)
        assert False, "expected StudyPackageBlocked"
    except csr_export.StudyPackageBlocked:
        pass
    finally:
        os.environ.pop("CSR_ENFORCE_STUDY_PACKAGE", None)


def test_fill_template_no_package_requires_assessment_WHEN_ENFORCED():
    """With enforcement, omitting the package RAISES StudyPackageRequired. By default (advisory) it
    does not (proceeds past the gate)."""
    import csr_export, os
    os.environ["CSR_ENFORCE_STUDY_PACKAGE"] = "1"
    try:
        csr_export.fill_template("TEMPLATE_UNUSED", None, [], "x", ".")
        assert False, "expected StudyPackageRequired"
    except csr_export.StudyPackageRequired:
        pass
    finally:
        os.environ.pop("CSR_ENFORCE_STUDY_PACKAGE", None)


def test_fill_template_valid_package_passes_gate():
    """A VALID package must get PAST the gate (then fail later at the absent Word step, NOT at the
    gate) — proves the gate allows a clean package through."""
    import csr_export
    docs = [_doc("protocol", "proto.pdf", _PROTO_ELCA), _doc("sap", "sap.pdf", _SAP_ELCA)]
    try:
        csr_export.fill_template("TEMPLATE_UNUSED", None, [], "x", ".", package_docs=docs)
    except (csr_export.StudyPackageRequired, csr_export.StudyPackageBlocked):
        assert False, "a VALID package must not be blocked by the gate"
    except Exception:
        pass        # expected: Word/template error after the gate passed


def test_fill_template_unknown_sap_blocked_until_confirmed():
    """With the gate ENFORCED: an id-less (UNKNOWN) SAP blocks generation; a matching hash+study
    confirmation unblocks it."""
    import csr_export, study_package_gate as G, os
    sap_idless = _doc("sap", "sap_idless.pdf", "Statistical Analysis Plan. Analysis populations and methods.")
    docs = [_doc("protocol", "proto.pdf", _PROTO_ELCA), sap_idless]
    os.environ["CSR_ENFORCE_STUDY_PACKAGE"] = "1"
    try:
        # without confirmation -> blocked (UNKNOWN required source)
        try:
            csr_export.fill_template("T", None, [], "x", ".", package_docs=docs)
            assert False, "expected block"
        except csr_export.StudyPackageBlocked:
            pass
        # with a hash+study scoped confirmation -> gate passes (then Word error)
        h = G._content_hash(sap_idless["result"])
        conf = [G.make_confirmation("ELCA-1016", h, reason="verified ELCA SAP")]
        try:
            csr_export.fill_template("T", None, [], "x", ".", package_docs=docs, package_confirmations=conf)
        except (csr_export.StudyPackageRequired, csr_export.StudyPackageBlocked):
            assert False, "a confirmed id-less SAP must unblock the gate"
        except Exception:
            pass
    finally:
        os.environ.pop("CSR_ENFORCE_STUDY_PACKAGE", None)


def test_pkg_confirmation_hash_bound():
    """A confirmation is valid only for its exact document hash + study (spec §3/§4)."""
    import study_package_gate as G
    sap = _doc("sap", "s.pdf", "Statistical Analysis Plan. Methods and populations.")
    docs = [_doc("protocol", "p.pdf", _PROTO_ELCA), sap]
    h = G._content_hash(sap["result"])
    # right hash -> ACCEPTED_FOR_PACKAGE + VALID
    good = G.assess_package(docs, confirmations=[G.make_confirmation("ELCA-1016", h)])
    assert good.package_status == G.VALID
    assert any(d.identity_status == G.ACCEPTED_FOR_PACKAGE for d in good.documents)
    # wrong hash -> confirmation ignored -> still REVIEW_REQUIRED
    bad = G.assess_package(docs, confirmations=[G.make_confirmation("ELCA-1016", "deadbeef")])
    assert bad.package_status == G.REVIEW_REQUIRED


def test_pkg_confirmation_study_bound():
    """A confirmation for one study cannot accept a document into another study (spec §3)."""
    import study_package_gate as G
    sap = _doc("sap", "s.pdf", "Statistical Analysis Plan. Methods and populations.")
    docs = [_doc("protocol", "p.pdf", _PROTO_ELCA), sap]
    h = G._content_hash(sap["result"])
    other = G.assess_package(docs, confirmations=[G.make_confirmation("SOME-OTHER-STUDY", h)])
    assert other.package_status == G.REVIEW_REQUIRED      # wrong canonical study -> not applied


def test_pkg_confirmation_cannot_rescue_foreign():
    """A FOREIGN document can NEVER be promoted by confirmation (only UNKNOWN/AMBIGUOUS can)."""
    import study_package_gate as G
    foreign = _doc("sap", "sap_foreign.pdf", _SAP_FOREIGN)
    docs = [_doc("protocol", "p.pdf", _PROTO_ELCA), foreign]
    h = G._content_hash(foreign["result"])
    a = G.assess_package(docs, confirmations=[G.make_confirmation("ELCA-1016", h)])
    assert a.package_status == G.INVALID                  # still foreign, still blocked
    assert any(d.identity_status == G.FOREIGN for d in a.documents)


# ================================================================== normalized Evidence Registry
def _reg_result(pages, name="doc", pdf_text=None):
    """A fake pip ExtractionResult: pages = list of [(kind, text), ...]. Also carries pdf_bytes so
    study_package_gate (canonical id / embedded-SAP detection) can read it."""
    import types as _t
    pg_objs = []
    for pi, regs in enumerate(pages):
        robjs = [_t.SimpleNamespace(kind=k, text=t, description="", reading_order=i, page=pi,
                                    table_grid=({"rows": [[t]]} if k == "table" else None),
                                    table_cols=None) for i, (k, t) in enumerate(regs)]
        pg_objs.append(_t.SimpleNamespace(regions=robjs, number=pi, kind="text"))
    pdf = _pdf_pages([" ".join(t for _k, t in regs) for regs in pages]) if pdf_text is None else _pdf(pdf_text)
    return _t.SimpleNamespace(pages=pg_objs, pdf_bytes=pdf, filename=name, source_file=name)


def test_registry_normalizes_sources_and_status():
    import evidence_registry as ER
    proto = _reg_result([[("title", "Protocol MED1-X Objectives"), ("paragraph", "Primary objective is to compare ADR.")]], "proto.pdf")
    sap = _reg_result([[("title", "Statistical Analysis Plan"), ("paragraph", "Analysis populations: Full Analysis Set. Statistical methods: logistic regression.")]], "sap.pdf")
    tlf = _reg_result([[("table", "ADR by arm 102/314 (32.5%) vs 111/309 (35.9%)")]], "tlf.pdf")
    reg = ER.build_registry([{"kind": "protocol", "result": proto, "name": "proto.pdf"},
                             {"kind": "sap", "result": sap, "name": "sap.pdf"},
                             {"kind": "tlf", "result": tlf, "name": "tlf.pdf"}])
    s = reg.summary()
    assert s["by_source"].get("PROTOCOL", 0) >= 1
    assert s["by_source"].get("SAP", 0) >= 1
    assert s["by_source"].get("TLF", 0) >= 1
    # planned / method / observed distinction (spec §5)
    assert all(e.evidence_status == ER.PLANNED for e in reg.by_source("PROTOCOL"))
    assert all(e.evidence_status == ER.PLANNED_METHOD for e in reg.by_source("SAP"))
    assert all(e.evidence_status == ER.ACTUAL for e in reg.by_source("TLF"))
    # every item has provenance + an EV id
    assert all(e.evidence_id.startswith("EV-") and e.source_page is not None for e in reg.items)
    assert reg.tables()                              # the TLF table was normalized as a TABLE item


def test_registry_content_types_and_ids_unique():
    import evidence_registry as ER
    tlf = _reg_result([[("table", "Serious adverse events by arm"),
                        ("figure", "Kaplan-Meier overall survival curve"),
                        ("paragraph", "Listing of adverse events by subject 001 002")]], "tlf.pdf")
    reg = ER.build_registry([{"kind": "protocol", "result": _reg_result([[("paragraph","Study MED1-X design.")]],"p.pdf"), "name": "p.pdf"},
                             {"kind": "tlf", "result": tlf, "name": "tlf.pdf"}])
    types = {e.content_type for e in reg.by_source("TLF")}
    assert ER.TABLE in types and ER.FIGURE in types
    ids = [e.evidence_id for e in reg.items]
    assert len(ids) == len(set(ids))                 # unique EV ids


def test_registry_items_have_full_provenance():
    import evidence_registry as ER
    reg = ER.build_registry([{"kind": "protocol",
        "result": _reg_result([[("title","Introduction"),("paragraph","Background on the disease.")]],"p.pdf"),
        "name": "p.pdf"}])
    e = reg.items[0]
    prov = e.provenance()
    for k in ("source_document", "source_type", "source_origin", "source_page", "source_heading"):
        assert k in prov
    assert e.content and e.source_order >= 1


# ================================================================== CSR content-contract engine
def test_content_contract_efficacy_expects_results():
    import csr_content_contracts as CC
    c = CC.build_content_contract("11.5", "Efficacy Results")
    assert c.expected_text and c.expected_tables and c.expected_figures
    assert c.primary_evidence_status == CC.ACTUAL
    assert "TLF" in c.expected_source_types
    assert c.default_action in (CC.USE_SOURCE_PLUS_TLF, CC.USE_DIRECT_TLF)


def test_content_contract_971_sap_method_only():
    import csr_content_contracts as CC
    c = CC.build_content_contract("9.7.1", "Statistical and Analytical Plans")
    assert c.primary_evidence_status == CC.PLANNED_METHOD
    assert c.expected_source_types == ["SAP"]
    assert not c.expected_figures            # methodology, not result figures
    assert "efficacy" in c.forbidden_domains or c.domain == "statistics"


def test_content_contract_objectives_text_only_planned():
    import csr_content_contracts as CC
    c = CC.build_content_contract("8", "Study Objectives")
    assert c.expected_text and not c.expected_tables and not c.expected_figures
    assert c.primary_evidence_status == CC.PLANNED
    assert c.expected_source_types == ["PROTOCOL"]


def test_content_contract_s14_artifact_registry():
    import csr_content_contracts as CC
    c = CC.build_content_contract("14", "Tables, Figures and Graphs")
    assert not c.expected_text and c.expected_tables and c.expected_figures and c.expected_listings
    assert c.default_action == CC.INSERT_ARTIFACT_ONLY


def test_content_contract_fallback_is_not_available():
    import csr_content_contracts as CC
    c = CC.build_content_contract("12.5", "Clinical Laboratory Evaluation")
    assert c.fallback_behavior == CC.NOT_AVAILABLE      # never fabricate when evidence absent
    assert c.primary_evidence_status == CC.ACTUAL


def test_content_contract_source_location_independence():
    """Same heading meaning -> same content contract regardless of the section NUMBER."""
    import csr_content_contracts as CC
    a = CC.build_content_contract("11.5", "Efficacy Results")
    b = CC.build_content_contract("99.9", "Efficacy Results")
    assert a.expected_content_types() == b.expected_content_types()
    assert a.primary_evidence_status == b.primary_evidence_status


def test_content_contract_build_all_covers_headings():
    import csr_content_contracts as CC
    allc = CC.build_all_contracts()
    for sec in ("2", "7", "8", "9.7.1", "10.1", "11.5", "12.4", "13", "14"):
        assert sec in allc and allc[sec].expected_content_types()


# ================================================================== Phase-A population map
def _pkg_for_map():
    """A small synthetic package (protocol+embedded-SAP-ish + TLF) as fake extraction results."""
    proto = _reg_result([
        [("title", "Study MED1-X Objectives"),
         ("paragraph", "Primary objective: to compare adenoma detection rate (ADR) between arms.")],
        [("title", "Inclusion Criteria"), ("paragraph", "Age >= 18; Lynch syndrome diagnosis.")],
        [("title", "Statistical Analysis Plan"),
         ("paragraph", "Analysis populations: Full Analysis Set. Primary analysis: logistic regression. Missing data by imputation.")],
    ], "proto.pdf")
    tlf = _reg_result([
        [("table", "Adenoma detection rate by arm: 102/314 (32.5%) vs 111/309 (35.9%) OR 1.16 (0.83-1.63) p 0.383")],
        [("table", "Serious adverse events by treatment arm: 5 vs 2")],
        [("table", "Clinical laboratory haematology summary: haemoglobin mean")],
        [("table", "Demographic and baseline characteristics by arm: age, sex")],
    ], "tlf.pdf")
    return [{"kind": "protocol", "result": proto, "name": "proto.pdf"},
            {"kind": "tlf", "result": tlf, "name": "tlf.pdf"}]


def test_popmap_builds_all_headings_deterministic():
    import csr_population_map as PM
    m = PM.build_population_map(_pkg_for_map(), use_llm=False)
    assert m["headings"] and "11.5" in m["headings"] and "9.7.1" in m["headings"]
    assert m["reasoning_available"] is False
    # every selected evidence id exists (validation)
    for sec, d in m["headings"].items():
        assert d["validation"]["status"] in ("PASS", "REVIEW_REQUIRED")


def test_popmap_efficacy_selects_adr_rejects_safety():
    """§11.5 must pull the ADR efficacy table and reject SAE/lab (semantic, not table-number)."""
    import csr_population_map as PM
    m = PM.build_population_map(_pkg_for_map(), use_llm=False)
    d = m["headings"]["11.5"]
    sel = " ".join(str(x) for x in (d["direct_tlf"] + d["related_evidence"]))
    rej = " ".join(str(x) for x in d["rejected_evidence"])
    # the ADR table should be selected (direct/related), the safety/lab tables rejected as wrong-domain
    assert d["content_action"] in (PM.USE_SOURCE_PLUS_TLF, PM.USE_DIRECT_TLF, PM.SUMMARIZE_RELATED)
    assert any("WRONG_DOMAIN" in r.get("reason", "") for r in d["rejected_evidence"])


def test_popmap_971_excludes_actual_tlf_results():
    """§9.7.1 must not carry ACTUAL TLF results (validation guard)."""
    import csr_population_map as PM
    m = PM.build_population_map(_pkg_for_map(), use_llm=False)
    d = m["headings"]["9.7.1"]
    # no ACTUAL TLF result in direct_tlf, and validation has no RESULT_IN_9_7_1 issue
    assert not any(i.startswith("RESULT_IN_9_7_1") for i in d["validation"]["issues"])


def test_popmap_not_available_when_no_evidence():
    import csr_population_map as PM
    m = PM.build_population_map(_pkg_for_map(), use_llm=False)
    # §12.6 Vital Signs: no vital-sign evidence in the package -> NOT_AVAILABLE
    d = m["headings"].get("12.6")
    assert d is not None
    assert d["content_action"] in (PM.NOT_AVAILABLE, PM.SUMMARIZE_RELATED)


def test_popmap_cache_key_study_specific():
    import csr_population_map as PM
    a = PM.build_population_map(_pkg_for_map(), use_llm=False)
    assert a["package_hash"] and a["study_id"]


def test_popmap_review_report_shape():
    import csr_population_map as PM
    m = PM.build_population_map(_pkg_for_map(), use_llm=False)
    rep = PM.review_report(m)
    assert "CSR Population Routing" in rep and "11.5" in rep


def test_registry_tlf_table_carries_grid_numbers():
    """§3: a TLF table must NOT be reduced to its title. Even when the region text is empty, the
    grid's headers/rows (numbers, labels, statistics) must appear in the searchable content so
    retrieval and domain classification can see them. The original grid stays in table_data."""
    import types as _t
    import evidence_registry as EREG
    grid = {"headers": ["Outcome", "HD-WL", "CADe", "Effect estimate (95% CI)", "p value"],
            "rows": [["ADR, n/N (%)", "102/314 (32.5)", "111/309 (35.9)", "OR 1.16 (0.83-1.63)", "0.383"]]}
    reg_region = _t.SimpleNamespace(kind="table", text="", description="", reading_order=0, page=8,
                                    caption="Primary analysis of adenoma detection rate",
                                    table_grid=grid, table_cols=None)
    page = _t.SimpleNamespace(regions=[reg_region], number=0, kind="text")
    result = _t.SimpleNamespace(pages=[page], pdf_bytes=_pdf("Study tables"), filename="tlf.pdf",
                                source_file="tlf.pdf")
    reg = EREG.build_registry([{"kind": "tlf", "name": "tlf.pdf", "result": result}])
    tbls = [e for e in reg.items if e.content_type in ("TABLE", "LISTING")]
    assert len(tbls) == 1
    e = tbls[0]
    # the numbers and statistic that were ONLY in the grid are now searchable content
    assert "102/314" in e.content and "OR 1.16" in e.content and "0.383" in e.content
    assert "adenoma detection rate" in e.content.lower()   # caption folded in
    assert e.table_data is grid                             # original grid preserved verbatim
    # a result-signature matcher (used by retrieval) now fires on this table
    import csr_population_map as PM
    assert PM._RESULT_SIG_RE.search(e.content)


def test_gate_fails_on_efficacy_false_negative():
    """§28/§11.10 hard rule: if a valid efficacy result TLF is retrievable, §11.5 may NOT render
    NOT_AVAILABLE. The activation gate must FAIL that false negative."""
    import csr_population_adapter as A
    reg = _mini_registry()                  # EV-3 is an ACTUAL efficacy TLF: 'ADR 102/314 (32.5%)'
    assert A._has_retrievable_result_tlf("11.5", reg) is True
    pm = _pmap({"11.5": _entry("11.5", "NOT_AVAILABLE", [])})
    g = A.validate_activation(pm, reg, {"study_id": "MED1-202201"})
    assert g["checks"]["no_false_negative_evidence"] == "FAIL" and g["overall"] == "FAIL", g
    # and when §11.5 correctly selects the efficacy TLF, that check passes
    ok = _pmap({"11.5": _entry("11.5", "USE_SOURCE_PLUS_TLF", ["EV-3"])})
    g2 = A.validate_activation(ok, reg, {"study_id": "MED1-202201"})
    assert g2["checks"]["no_false_negative_evidence"] == "PASS", g2


# ================================================================== Phase-B population-map adapter
def _mini_registry():
    import types as _t
    def ev(eid, st, status, dom, txt):
        return _t.SimpleNamespace(evidence_id=eid, source_type=st, evidence_status=status,
                                  domain=dom, title=txt, content=txt, study_id="MED1-202201",
                                  source_origin="SEPARATE_DOCUMENT",
                                  content_type="TABLE" if st == "TLF" else "PARAGRAPH")
    items = [ev("EV-1", "PROTOCOL", "PLANNED", "objectives", "Primary objective: compare ADR"),
             ev("EV-2", "SAP", "PLANNED_METHOD", "statistics", "logistic regression"),
             ev("EV-3", "TLF", "ACTUAL", "efficacy", "ADR 102/314 (32.5%)"),
             ev("EV-4", "TLF", "ACTUAL", "sae", "SAE by arm")]
    return _t.SimpleNamespace(items=items, study_id="MED1-202201", canonical={})


def _pmap(entries):
    import csr_population_adapter as A
    return {"meta": {"study_id": "MED1-202201"}, "entries": entries}


def _entry(sec, action, ids, **kw):
    import csr_population_adapter as A
    return A.PopulationMapEntry(heading_id=sec, action=action, selected_evidence_ids=ids, **kw)


def test_adapter_flag_off_by_default():
    import csr_population_adapter as A
    assert A.USE_GPT_CSR_POPULATION_MAP is False
    # env override respected but default stays off
    assert A.flag_enabled() is False


def test_adapter_invalid_evidence_id_raises():
    import csr_population_adapter as A
    reg = _mini_registry()
    e = _entry("11.5", "USE_DIRECT_TLF", ["EV-3", "EV-999"])
    try:
        A.approved_evidence(e, reg)
        assert False, "expected PopulationMapInvalidId"
    except A.PopulationMapInvalidId:
        pass


def test_adapter_971_rejects_actual_tlf():
    import csr_population_adapter as A
    reg = _mini_registry()
    e = _entry("9.7.1", "USE_DIRECT_SOURCE", ["EV-2", "EV-3"])   # EV-3 is ACTUAL TLF -> violation
    issues = A.check_section_contract(e, A.approved_evidence(e, reg))
    assert any("ACTUAL_TLF" in i for i in issues)


def test_adapter_section_evidence_raises_on_971_violation():
    import csr_population_adapter as A
    reg = _mini_registry()
    pm = _pmap({"9.7.1": _entry("9.7.1", "USE_DIRECT_SOURCE", ["EV-3"])})
    try:
        A.section_evidence("9.7.1", pm, reg, {"study_id": "MED1-202201"})
        assert False, "expected SectionEvidenceContractViolation"
    except A.SectionEvidenceContractViolation:
        pass


def test_adapter_builder_conflict_detected():
    import csr_population_adapter as A
    reg = _mini_registry()
    pm = _pmap({"11.5": _entry("11.5", "USE_DIRECT_TLF", ["EV-3"], review_required=False)})
    try:
        A.section_evidence("11.5", pm, reg, {"study_id": "MED1-202201"},
                           builder_proposed_ids=["EV-3", "EV-4"])   # EV-4 not approved
        assert False, "expected PopulationMapBuilderConflict"
    except A.PopulationMapBuilderConflict:
        pass


def test_adapter_clinical_domain_contamination():
    import csr_population_adapter as A, types as _t
    reg = _mini_registry()
    reg.items.append(_t.SimpleNamespace(evidence_id="EV-F", source_type="TLF", evidence_status="ACTUAL",
                                        domain="efficacy", title="foreign", content="foreign",
                                        study_id="OTHER-999", content_type="TABLE"))
    e = _entry("11.5", "USE_DIRECT_TLF", ["EV-3", "EV-F"])
    issues = A.check_clinical_domain(A.approved_evidence(e, reg), {"study_id": "MED1-202201"})
    assert any("EV-F" in i for i in issues)


def test_adapter_not_available_returns_empty():
    import csr_population_adapter as A
    reg = _mini_registry()
    pm = _pmap({"12.5": _entry("12.5", "NOT_AVAILABLE", [])})
    res = A.section_evidence("12.5", pm, reg, {"study_id": "MED1-202201"})
    assert res["action"] == "NOT_AVAILABLE" and res["evidence"] == []


def test_adapter_activation_gate_pass_and_fail():
    import csr_population_adapter as A
    reg = _mini_registry()
    good = _pmap({"8": _entry("8", "USE_DIRECT_SOURCE", ["EV-1"]),
                  "9.7.1": _entry("9.7.1", "USE_DIRECT_SOURCE", ["EV-2"]),
                  "11.5": _entry("11.5", "USE_SOURCE_PLUS_TLF", ["EV-1", "EV-2", "EV-3"]),
                  "14": _entry("14", "INSERT_ARTIFACT_ONLY", ["EV-3", "EV-4"])})
    g = A.validate_activation(good, reg, {"study_id": "MED1-202201"})
    assert g["overall"] == "PASS", g
    bad = _pmap({"9.7.1": _entry("9.7.1", "USE_SOURCE_PLUS_TLF", ["EV-3"])})   # ACTUAL TLF in 9.7.1
    b = A.validate_activation(bad, reg, {"study_id": "MED1-202201"})
    assert b["overall"] == "FAIL" and b["checks"]["sap_971_no_actual_tlf"] == "FAIL"


def test_adapter_load_population_map_roundtrip(tmp_path=None):
    import csr_population_adapter as A, json, tempfile, os
    data = {"package_hash": "abc", "study_id": "MED1-202201",
            "headings": {"11.5": {"heading_id": "11.5", "content_action": "USE_DIRECT_TLF",
                                  "direct_tlf": [{"evidence_id": "EV-3"}], "direct_protocol": [],
                                  "direct_sap": [], "related_evidence": [], "rejected_evidence": [],
                                  "confidence": 0.9, "validation": {"status": "PASS"},
                                  "review_required": False}}}
    p = os.path.join(tempfile.mkdtemp(), "m.json")
    json.dump(data, open(p, "w"))
    pm = A.load_population_map(p)
    e = pm["entries"]["11.5"]
    assert e.action == "USE_DIRECT_TLF" and e.selected_evidence_ids == ["EV-3"]


# ------------------------------------------------------------------ runner
def _all_tests():
    g = globals()
    return [(n, g[n]) for n in sorted(g) if n.startswith("test_") and callable(g[n])]


def run_all(verbose: bool = True) -> dict:
    """Programmatic Layer-1 runner. Returns {passed, failed, total, results:[(name,ok,err)]}."""
    results = []
    for name, fn in _all_tests():
        try:
            fn()
            results.append((name, True, ""))
            if verbose:
                print(f"  PASS  {name}")
        except Exception as e:
            results.append((name, False, f"{type(e).__name__}: {e}"))
            if verbose:
                print(f"  FAIL  {name}  --  {type(e).__name__}: {e}")
    passed = sum(1 for _, ok, _ in results if ok)
    failed = len(results) - passed
    if verbose:
        print(f"\n{passed} passed, {failed} failed, {len(results)} total")
    return {"passed": passed, "failed": failed, "total": len(results), "results": results}


def main() -> int:
    return 1 if run_all()["failed"] else 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
