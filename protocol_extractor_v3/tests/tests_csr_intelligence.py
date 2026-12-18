"""Regression tests for the persistent evidence store, template contracts,
abbreviation reconciliation, selection schema and generation checks.

These tests use synthetic evidence. They do not call GPT-OSS and they do not
rebuild a regulatory Word file.
"""
from __future__ import annotations

import os
import tempfile

from evidence_registry import EvidenceItem, EvidenceRegistry


def _item(eid, source, text, *, kind="PARAGRAPH", status=None, domain="", title="",
          heading="", page=1, study="STUDY-1", doc="protocol.pdf", grid=None, caption="",
          origin="SEPARATE_DOCUMENT"):
    if status is None:
        status = {"PROTOCOL": "PLANNED", "SAP": "PLANNED_METHOD", "TLF": "ACTUAL"}.get(source, "PLANNED")
    return EvidenceItem(
        evidence_id=eid, source_document=doc, source_type=source, source_origin=origin,
        source_page=page, source_heading=heading, content_type=kind, title=title,
        caption=caption, content=text, table_data=grid, source_order=int(eid.split("-")[-1]),
        study_id=study, evidence_status=status, domain=domain,
    )


def _registry(*items, study="STUDY-1"):
    return EvidenceRegistry(items=list(items), study_id=study)


def test_cache_key_changes_when_document_hash_changes():
    from evidence_store import cache_key
    base = dict(package_id="STUDY-1", template_version="t1",
                extraction_schema_version="s1", prompt_version="p1", config_fingerprint="c1")
    a = cache_key(document_hashes=["aaa"], **base)
    b = cache_key(document_hashes=["bbb"], **base)
    assert a != b


def test_table_grid_roundtrips_as_structure():
    from evidence_store import EvidenceStore
    grid = {"headers": ["Arm", "n (%)"], "rows": [["A", "10 (50%)"], ["B", "8 (40%)"]],
            "footnotes": ["CI = confidence interval"]}
    item = _item("EV-000001", "TLF", "Disposition by arm\nArm | n (%)\nA | 10 (50%)",
                 kind="TABLE", domain="disposition", title="Disposition", doc="tlf-a.pdf",
                 grid=grid, caption="CI = confidence interval")
    reg = _registry(item)
    path = os.path.join(tempfile.mkdtemp(), "evidence.sqlite")
    store = EvidenceStore(path)
    store.save_registry(reg, package_id="STUDY-1")
    loaded = store.load_items("STUDY-1")
    store.close()
    assert loaded[0]["structured_content"]["table"]["rows"] == grid["rows"]
    assert loaded[0]["structured_content"]["table"]["headers"] == grid["headers"]
    assert "10 (50%)" in loaded[0]["full_text"]


def test_multiple_tlf_documents_keep_separate_hashes():
    from evidence_store import EvidenceStore
    a = _item("EV-000001", "TLF", "Screened 40. Randomized 30.", kind="TABLE", doc="tlf-1.pdf",
              title="Disposition", domain="disposition", grid={"headers": ["n"], "rows": [["40"]]})
    b = _item("EV-000002", "TLF", "Age median 64. Male 18.", kind="TABLE", doc="tlf-2.pdf",
              title="Demographics", domain="demographics", grid={"headers": ["Age"], "rows": [["64"]]})
    path = os.path.join(tempfile.mkdtemp(), "evidence.sqlite")
    store = EvidenceStore(path)
    store.save_registry(_registry(a, b), package_id="STUDY-1")
    rows = store.load_items("STUDY-1")
    store.close()
    assert {r["document_name"] for r in rows} == {"tlf-1.pdf", "tlf-2.pdf"}
    assert rows[0]["document_hash"] != rows[1]["document_hash"]


def test_duplicate_evidence_is_flagged_not_deleted():
    from evidence_store import EvidenceStore
    text = "Primary objective is to estimate the detection rate."
    a = _item("EV-000001", "PROTOCOL", text, heading="Objectives")
    b = _item("EV-000002", "PROTOCOL", text, heading="Objectives")
    path = os.path.join(tempfile.mkdtemp(), "evidence.sqlite")
    store = EvidenceStore(path)
    store.save_registry(_registry(a, b), package_id="STUDY-1")
    rows = store.load_items("STUDY-1")
    store.close()
    assert len(rows) == 2
    assert rows[1]["validation_status"] == "DUPLICATE_CONTENT"


def test_amendment_text_changes_cache_key():
    from evidence_store import EvidenceStore
    path = os.path.join(tempfile.mkdtemp(), "evidence.sqlite")
    store = EvidenceStore(path)
    first = _item("EV-000001", "PROTOCOL", "Protocol amendment 1. Sample size 100.")
    k1 = store.save_registry(_registry(first), package_id="STUDY-1", template_version="t1",
                             prompt_version="p1", config_fingerprint="off")
    second = _item("EV-000001", "PROTOCOL", "Protocol amendment 2. Sample size 120.")
    k2 = store.save_registry(_registry(second), package_id="STUDY-1", template_version="t1",
                             prompt_version="p1", config_fingerprint="off")
    store.close()
    assert k1 != k2


def test_same_number_different_heading_meaning():
    from csr_template_intelligence import build_contracts
    rows = [
        ("9.1", "Overall Study Design and Plan", ""),
        ("9.1", "Clinical Laboratory Evaluation", ""),
    ]
    contracts = list(build_contracts(rows).values())
    assert contracts[0].heading_id != contracts[1].heading_id
    assert contracts[0].heading_number == contracts[1].heading_number == "9.1"
    assert contracts[0].domain != contracts[1].domain
    assert "TLF" not in contracts[0].expected_source_types
    assert "TLF" in contracts[1].expected_source_types


def test_custom_heading_is_not_forced_into_a_fixed_number():
    from csr_template_intelligence import contract_for_heading
    custom = contract_for_heading("4.2", "Device calibration procedure", "")
    design = contract_for_heading("9.1", "Overall Study Design and Plan", "")
    assert custom.heading_id != design.heading_id
    assert custom.heading_purpose


def test_retrieval_accepts_differently_named_source_heading():
    import csr_content_contracts as cc
    import csr_population_map as pm
    contract = cc.build_content_contract("11.2", "11.2 Demographic and Baseline Characteristics")
    table = _item(
        "EV-000010", "TLF",
        "Age median 64 years. Sex male 18 female 12. Race recorded at baseline.",
        kind="TABLE", domain="demographics", title="Subject characteristics",
        heading="Appendix outputs", doc="tlf.pdf",
        grid={"headers": ["Age", "Sex"], "rows": [["64", "Male 18"]]},
    )
    scored = pm._retrieve(contract, [table], None, min_score=0.01)
    assert any(p["evidence_id"] == "EV-000010" for _s, p in scored)


def test_similar_title_wrong_domain_table_is_rejected():
    import csr_content_contracts as cc
    import csr_population_map as pm
    contract = cc.build_content_contract("11.2", "11.2 Demographic and Baseline Characteristics")
    wrong = _item(
        "EV-000011", "TLF", "Adverse event TEAE by preferred term. Nausea 4 (10%).",
        kind="TABLE", domain="ae", title="Subject characteristics", doc="tlf.pdf",
        grid={"headers": ["Preferred term", "n (%)"], "rows": [["Nausea", "4 (10%)"]]},
    )
    decision = pm._deterministic_decision(contract, pm._retrieve(contract, [wrong], None, min_score=0.0) or [(0.4, pm._item_profile(wrong))])
    selected = [r["evidence_id"] for r in decision.direct_tlf]
    assert "EV-000011" not in selected


def test_objectives_are_not_taken_from_a_result_table():
    from csr_generation_validation import pre_generation_checks
    from csr_template_intelligence import build_contracts
    result = _item("EV-000020", "TLF", "Detection rate 32.5% versus 35.9%.", kind="TABLE",
                   domain="efficacy", doc="tlf.pdf", grid={"headers": ["Rate"], "rows": [["32.5%"]]})
    reg = _registry(result)
    contracts = build_contracts([("8", "Study Objectives", "")])
    decision = {"8": {"content_action": "USE_DIRECT_TLF", "direct_tlf": [
        {"evidence_id": "EV-000020", "content_type": "TABLE"}], "direct_protocol": [],
        "direct_sap": [], "related_evidence": [], "rejected_evidence": [], "review_required": False,
        "validation": {"status": "PASS", "issues": []}}}
    report = pre_generation_checks(registry=reg, contracts=contracts, decisions=decision, package_status="VALID")
    assert any(f["code"] == "PLANNED_FACT_REPLACED" for f in report["findings"])
    assert report["blocks_final"] is True


def test_statistical_method_rejects_actual_tlf():
    from csr_generation_validation import pre_generation_checks
    from csr_template_intelligence import build_contracts
    result = _item("EV-000021", "TLF", "Odds ratio 1.2 p=0.04", kind="TABLE", domain="efficacy",
                   doc="tlf.pdf", grid={"headers": ["OR"], "rows": [["1.2"]]})
    reg = _registry(result)
    contracts = build_contracts([("9.7.1", "Statistical and Analytical Plans", "9.7")])
    decision = {"9.7.1": {"content_action": "USE_DIRECT_TLF", "direct_tlf": [
        {"evidence_id": "EV-000021", "content_type": "TABLE"}], "direct_protocol": [],
        "direct_sap": [], "related_evidence": [], "review_required": False,
        "validation": {"status": "PASS", "issues": []}}}
    report = pre_generation_checks(registry=reg, contracts=contracts, decisions=decision)
    assert any(f["code"] == "RESULT_IN_METHODS" for f in report["findings"])


def test_unknown_evidence_id_is_rejected():
    from csr_selection import validate_selection
    payload = {
        "target_heading_id": "11.2",
        "selected_table_evidence_ids": ["EV-NOPE"],
        "selected_narrative_evidence_ids": ["EV-000001"],
        "rejected_evidence": [{"evidence_id": "EV-000002", "relationship": "WRONG_SUBDOMAIN", "reason": "labs"}],
        "proposed_population_actions": ["USE_DIRECT_TLF"],
        "confidence": 0.8,
    }
    checked = validate_selection(payload, {"EV-000001", "EV-000002"})
    assert "EV-NOPE" not in checked["selection"]["selected_table_evidence_ids"]
    assert any(i.startswith("UNKNOWN_EVIDENCE_ID") for i in checked["issues"])
    assert checked["selection"]["rejected_evidence"][0]["relationship"] == "WRONG_SUBDOMAIN"


def test_missing_evidence_does_not_become_filler():
    from csr_selection import validate_selection
    checked = validate_selection(
        {"target_heading_id": "12.4", "selected_narrative_evidence_ids": [], "confidence": 0.9,
         "proposed_population_actions": ["USE_DIRECT_SOURCE"]},
        set())
    assert checked["selection"]["proposed_population_actions"] == ["NOT_AVAILABLE"]
    assert checked["selection"]["missing_content"]


def test_abbreviation_reconciliation_cases():
    from abbreviation_engine import AbbreviationIntelligenceEngine
    protocol = _item("EV-000100", "PROTOCOL",
                     "A randomized controlled trial (RCT) was planned. AE = adverse event.",
                     heading="Design")
    sap = _item("EV-000101", "SAP", "RCT = randomized controlled trial. FAS (full analysis set).",
                doc="sap.pdf", heading="Populations")
    tlf = _item("EV-000102", "TLF", "AE = analytic estimate. ADR (adenoma detection rate).",
                kind="TABLE", doc="tlf.pdf", heading="Outputs",
                grid={"headers": ["ADR (adenoma detection rate)", "n"], "rows": [["10", "2"]]},
                caption="CI: confidence interval.")
    foreign = _item("EV-000103", "PROTOCOL", "HIV = human immunodeficiency virus.",
                    study="OTHER-STUDY", doc="foreign.pdf")
    code = _item("EV-000104", "PROTOCOL", "The device code MED1 was used in the schedule.")
    bare = _item("EV-000105", "PROTOCOL", "The ALT value was listed without a glossary entry.")
    reg_items = [protocol, sap, tlf, foreign, code, bare]
    engine = AbbreviationIntelligenceEngine("STUDY-1", "STUDY-1")
    found = engine.discover(reg_items)
    assert all(c["study_id"] != "OTHER-STUDY" for c in found)
    csr = "The RCT enrolled participants. AE rates and the ADR were reported. ALT was reviewed. MED1 was the device code."
    result = engine.reconcile(found, csr_text=csr, use_llm=False)
    by_key = {r.normalized_key: r for r in result["records"]}
    assert "randomized controlled trial" in by_key["rct"].validated_expansion.lower()
    assert by_key["rct"].occurrence_count >= 2
    assert by_key["ae"].conflict_status == "UNRESOLVED"
    assert by_key["ae"].validated_expansion == ""
    assert by_key["adr"].validated_expansion
    assert by_key["med1"].definition_status == "NOT_AN_ABBREVIATION"
    assert "HIV" not in result["qa"]["accepted"]
    assert any(r.canonical_abbreviation == "ALT" for r in result["records"] if r.definition_status == "UNDEFINED")
    assert "ALT" in result["qa"]["missing_definitions"] or any(
        r.canonical_abbreviation == "ALT" and r.used_in_csr for r in result["accepted"])
    source_only = engine.reconcile(found, csr_text="No abbreviations here.", use_llm=False)
    assert "RCT" not in [r.canonical_abbreviation for r in source_only["accepted"]]


def test_population_pass_does_not_call_the_model(tmp_path=None):
    from csr_intelligence import run_intelligence_pass
    objective = _item("EV-000200", "PROTOCOL", "The primary objective is to estimate the detection rate.",
                      heading="Objectives", domain="objectives")
    table = _item("EV-000201", "TLF", "Age median 64 years. Sex male 18 female 12.",
                  kind="TABLE", domain="demographics", title="Baseline characteristics", doc="tlf.pdf",
                  grid={"headers": ["Age", "Sex"], "rows": [["64", "Male 18"]]},
                  caption="SD = standard deviation.")
    reg = _registry(objective, table)
    path = os.path.join(tempfile.mkdtemp(), "pass.sqlite")
    headings = [("8", "Study Objectives", ""), ("11.2", "Demographic and Baseline Characteristics", "11")]
    out = run_intelligence_pass(
        reg, store_path=path, use_llm=False, csr_text="Age and SD were described. The primary objective was stated.",
        headings=headings, package_status="VALID",
        rendered_sections={
            "8": "The primary objective is to estimate the detection rate.",
            "11.2": "Baseline age and sex were tabulated. Evidence: EV-000201.",
        })
    assert out["llm_called"] is False
    assert out["stored_items"] == 2
    assert out["final_status"] == "REVIEW_REQUIRED"
    rec8 = next(r for r in out["population_records"] if r["heading_id"] == "8")
    assert "EV-000200" in rec8["selected_evidence_ids"]
    assert rec8["claims"] == []
    assert out["post_generation"]["blocks_final"] is False


def test_review_docx_preserves_table_and_abbreviations():
    try:
        import docx
    except Exception:
        return
    from abbreviation_engine import final_abbreviation_rows, AbbreviationIntelligenceEngine
    item = _item("EV-000300", "PROTOCOL", "A randomized controlled trial (RCT) was planned.", domain="design")
    engine = AbbreviationIntelligenceEngine("STUDY-1", "STUDY-1")
    rows = final_abbreviation_rows(engine.reconcile(
        engine.discover([item]), csr_text="The RCT was planned.", use_llm=False)["accepted"])
    path = os.path.join(tempfile.mkdtemp(), "review.docx")
    document = docx.Document()
    document.add_heading("8 Study Objectives", level=1)
    document.add_paragraph("The primary objective is to estimate the detection rate. Source EV-000300.")
    document.add_heading("11.2 Demographic and Baseline Characteristics", level=1)
    grid = document.add_table(rows=2, cols=2)
    grid.cell(0, 0).text = "Arm"
    grid.cell(0, 1).text = "n (%)"
    grid.cell(1, 0).text = "A"
    grid.cell(1, 1).text = "10 (50%)"
    document.add_paragraph("Footnote: percentages use the treated population.")
    document.add_heading("4 Abbreviations", level=1)
    abbr = document.add_table(rows=1 + len(rows), cols=2)
    abbr.cell(0, 0).text = "Abbreviation"
    abbr.cell(0, 1).text = "Validated expansion"
    for i, row in enumerate(rows, start=1):
        abbr.cell(i, 0).text = row["Abbreviation"]
        abbr.cell(i, 1).text = row["Validated expansion"]
    document.save(path)
    opened = docx.Document(path)
    assert "Study Objectives" in opened.paragraphs[0].text or any("Objectives" in p.text for p in opened.paragraphs)
    assert opened.tables[0].cell(1, 1).text == "10 (50%)"
    assert opened.tables[0].rows[0].cells[1].text == "n (%)"
    assert any(c.text == "RCT" for c in opened.tables[1].rows[1].cells)


def test_foreign_package_blocks_final():
    from csr_generation_validation import pre_generation_checks
    from csr_template_intelligence import build_contracts
    report = pre_generation_checks(
        registry=_registry(), contracts=build_contracts([("8", "Study Objectives", "")]),
        decisions={}, package_status="INVALID")
    assert report["blocks_final"] is True
    assert report["status"] == "FAIL"


def test_post_render_flags_placeholder_and_missing_provenance():
    from csr_generation_validation import post_generation_checks
    reg = _registry(_item("EV-000001", "PROTOCOL", "Primary objective is stated."))
    report = post_generation_checks(
        required_headings=[("8", "Study Objectives")],
        rendered_sections={"8": "TBD objective text"},
        abbreviation_rows=[],
        selected_evidence={"8": []},
        registry=reg)
    assert any(f["code"] == "PLACEHOLDER" for f in report["findings"])
    assert any(f["code"] == "PROVENANCE_MISSING" for f in report["findings"])


if __name__ == "__main__":
    import traceback
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASS", name)
            except Exception:
                failed += 1
                print("FAIL", name)
                traceback.print_exc()
    raise SystemExit(failed)
