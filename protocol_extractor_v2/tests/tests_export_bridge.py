"""Opt-in export bridge, claim provenance, and template-contract coverage."""
from __future__ import annotations

import os
import tempfile


def _pdf(text):
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    y = 72
    for line in text.splitlines():
        page.insert_text((72, y), line[:110])
        y += 14
    raw = doc.tobytes()
    doc.close()
    return raw


def _package():
    import types
    proto_text = (
        "Protocol Number: STUDY-1\n"
        "A randomized controlled trial (RCT) was planned.\n"
        "The primary objective is to estimate the detection rate.\n"
    )
    pages = [types.SimpleNamespace(
        regions=[
            types.SimpleNamespace(kind="title", text="Study Objectives", description="",
                                  reading_order=0, page=0, table_grid=None, table_cols=None),
            types.SimpleNamespace(kind="paragraph", text="The primary objective is to estimate the detection rate.",
                                  description="", reading_order=1, page=0, table_grid=None, table_cols=None,
                                  caption=""),
            types.SimpleNamespace(kind="paragraph", text="A randomized controlled trial (RCT) was planned.",
                                  description="", reading_order=2, page=0, table_grid=None, table_cols=None,
                                  caption=""),
        ],
        number=0, kind="text")]
    result = types.SimpleNamespace(pages=pages, pdf_bytes=_pdf(proto_text), filename="protocol.pdf",
                                   source_file="protocol.pdf")
    return [{"kind": "protocol", "name": "protocol.pdf", "result": result}]


def test_population_map_flag_stays_off():
    import csr_population_adapter as adapter
    os.environ.pop("CSR_USE_POPULATION_MAP", None)
    assert adapter.USE_GPT_CSR_POPULATION_MAP is False
    assert adapter.flag_enabled() is False


def test_prepare_is_deterministic_and_records_flags():
    from csr_export_bridge import prepare
    os.environ.pop("CSR_INTELLIGENCE_USE_LLM", None)
    prepared = prepare(_package())
    assert prepared["model_version"] == "deterministic"
    assert prepared["llm_output_written"] is False
    assert prepared["feature_flags"]["CSR_INTELLIGENCE_USE_LLM"] is False
    assert prepared["final_status"] == "REVIEW_REQUIRED"
    assert prepared["contract_coverage"]["missing_contracts"] == []
    assert any(c["validation_status"] == "SUPPORTED" and c["transformation"] == "COPY"
               for c in prepared["claims"])
    assert any(row[0] == "RCT" and row[1] and row[2] == "doc" for row in prepared["abbr_rows"])


def test_per_section_rollout_is_explicit_and_artifacts_are_not_duplicated():
    import types
    from csr_export_bridge import prepare
    docs = _package()
    tlf_text = "Age median 64 years. Sex male 18 female 12."
    tlf_result = types.SimpleNamespace(
        pages=[types.SimpleNamespace(regions=[types.SimpleNamespace(
            kind="table", text=tlf_text, description="", reading_order=0, page=0,
            table_grid={"headers": ["Age", "Sex"], "rows": [["64", "Male 18"]]},
            table_cols=None, caption="")], number=0, kind="text")],
        pdf_bytes=_pdf("Protocol Number: STUDY-1\n" + tlf_text),
        filename="tlf.pdf", source_file="tlf.pdf")
    docs.append({"kind": "tlf", "name": "tlf.pdf", "result": tlf_result})
    renderer_item = types.SimpleNamespace(
        key="T-1", name="Subject baseline characteristics", title="",
        markdown=tlf_text, footnote="", caption="")
    old = os.environ.get("CSR_INTELLIGENCE_SECTIONS")
    os.environ["CSR_INTELLIGENCE_SECTIONS"] = "11,12"
    try:
        prepared = prepare(docs, tlf_items=[renderer_item])
    finally:
        if old is None:
            os.environ.pop("CSR_INTELLIGENCE_SECTIONS", None)
        else:
            os.environ["CSR_INTELLIGENCE_SECTIONS"] = old
    assert prepared["section_integration"]["11"] == "ENABLED"
    assert prepared["section_integration"]["12"] == "ENABLED"
    bundles = prepared["export_bundles"]
    mapped = [b for b in bundles.values() if renderer_item in b.selected_tables]
    assert len(mapped) <= 1
    assert all(getattr(b, "authoritative", False) for b in bundles.values())


def test_conflicting_abbreviation_is_not_resolved():
    from abbreviation_engine import AbbreviationIntelligenceEngine, final_abbreviation_rows
    from evidence_registry import EvidenceItem, EvidenceRegistry
    from csr_export_bridge import _export_rows
    a = EvidenceItem("EV-1", "p.pdf", "PROTOCOL", content_type="PARAGRAPH", content="AE = adverse event.",
                     study_id="STUDY-1", evidence_status="PLANNED", source_page=1)
    b = EvidenceItem("EV-2", "t.pdf", "TLF", content_type="PARAGRAPH", content="AE = analytic estimate.",
                     study_id="STUDY-1", evidence_status="ACTUAL", source_page=2)
    engine = AbbreviationIntelligenceEngine("STUDY-1", "STUDY-1")
    result = engine.reconcile(engine.discover([a, b]), csr_text="AE rates were reviewed.", use_llm=False)
    rows = _export_rows(final_abbreviation_rows(result["accepted"]))
    ae = [r for r in rows if r[0] == "AE"]
    assert ae and ae[0][1] == "Unresolved conflict — review required" and ae[0][2] == "review"
    assert EvidenceRegistry  # registry type remains the source object


def test_docx_inspection_flags_silent_resolution():
    import docx
    from csr_export_bridge import _inspect_docx
    path = os.path.join(tempfile.mkdtemp(), "abbr.docx")
    document = docx.Document()
    document.add_paragraph("The RCT continues.")
    document.add_paragraph("AE")
    document.save(path)
    info = _inspect_docx(path, [("RCT", "randomized controlled trial", "doc"), ("AE", "adverse event", "review")])
    assert info["inspected"] is True
    assert info["visual_layout_reviewed"] is False
    assert info["silent_conflict_resolution"] == ["AE"]


def test_coverage_reports_unresolved_custom_heading():
    from csr_contract_coverage import coverage_report
    report = coverage_report([("4.9", "Device calibration procedure", "")])
    assert report["missing_contracts"] == []
    assert report["unresolved_interpretation"]
    assert report["incorrect_content_types"] == []


def test_template_fused_word_headings_match_conservatively():
    from csr_contract_coverage import coverage_report
    report = coverage_report(
        observed_template_headings=[
            "DRUGDOSE AND RELATIONSHIP TO RESPONSE",
            "INCIDENCE OFADVERSE EVENTS",
        ])
    assert report["unsupported_template_nodes"] == []
    pairs = {(r["original"], r["matched_title"]) for r in report["normalization_decisions"]}
    assert ("DRUGDOSE AND RELATIONSHIP TO RESPONSE",
            "Drug Dose and Relationship to Response") in pairs
    assert ("INCIDENCE OFADVERSE EVENTS", "Incidence of Adverse Events") in pairs


def test_heading_normalization_does_not_fuzzy_merge_distinct_titles():
    from csr_contract_coverage import match_title
    known = {"Adverse Events", "Serious Adverse Events", "Incidence of Adverse Events"}
    assert match_title("Adverse Event Outcomes", known)["status"] == "UNSUPPORTED"
    assert match_title("SERIOUS ADVERSE EVENTS", known)["matched_title"] == "Serious Adverse Events"


def test_actual_template_contracts_have_deterministic_profiles():
    from csr_contract_coverage import coverage_report
    report = coverage_report()
    resolved = {r["heading_number"] for r in report["unresolved_interpretation"]}
    for number in ("3", "4", "5.3", "7.1", "7.2", "9.3.3", "9.8", "11.1",
                   "11.5.2.1", "11.5.3", "11.5.5", "12.7", "13", "14", "15"):
        assert number not in resolved
    assert report["missing_contracts"] == []
    assert report["incorrect_content_types"] == []


def test_claim_copy_versus_unsupported():
    import types
    from csr_claim_provenance import claims_from_content
    from evidence_registry import EvidenceItem, EvidenceRegistry
    item = EvidenceItem("EV-9", "p.pdf", "PROTOCOL", content_type="PARAGRAPH",
                        content="The primary objective is to estimate the detection rate.",
                        study_id="S", evidence_status="PLANNED", source_page=3)
    trace = types.SimpleNamespace(evidence_id="EV-9")
    content = types.SimpleNamespace(
        heading_id="8", narrative="The primary objective is to estimate the detection rate.\n\nThe drug cured every patient.",
        traceability=[trace], artifacts=[])
    claims = claims_from_content(content, EvidenceRegistry(items=[item], study_id="S"))
    by = {c["claim_text"][:24]: c for c in claims}
    copied = next(c for c in claims if c["transformation"] == "COPY")
    assert copied["evidence_ids"] == ["EV-9"]
    assert copied["source_page"] == 3
    unsupported = next(c for c in claims if "cured" in c["claim_text"])
    assert unsupported["validation_status"] == "REVIEW_REQUIRED"
    assert unsupported["evidence_ids"] == []
    assert by


def test_template_aliases_resolve_without_merging_distinct_headings():
    from csr_contract_coverage import coverage_report
    from csr_template_intelligence import contract_for_heading
    report = coverage_report(observed_template_headings=[
        "STATISTICAL/ANALYTICAL ISSUES",
        "ADVERSE EVENTS (AE\u2019s)",
        "DRUGDOSE AND RELATIONSHIP TO RESPONSE",
        "INCIDENCE OFADVERSE EVENTS",
    ])
    assert report["unsupported_template_nodes"] == []
    assert report["ambiguous_heading_matches"] == []
    recorded = {row["original"] for row in report["normalization_decisions"]}
    assert "STATISTICAL/ANALYTICAL ISSUES" in recorded
    assert "ADVERSE EVENTS (AE\u2019s)" in recorded
    dose = contract_for_heading(
        "11.5.4", "DRUGDOSE AND RELATIONSHIP TO RESPONSE", "11.5", "efficacy-results")
    related = contract_for_heading(
        "12.2.3", "Treatment Related Adverse Events", "12.2", "adverse-events")
    assert "exposure-response" in dose.heading_purpose
    assert "planned treatment" not in dose.heading_purpose.lower()
    assert "relationship" in related.heading_purpose.lower()
    assert "planned treatment" not in related.heading_purpose.lower()


def test_efficacy_result_bundle_does_not_repeat_planned_background():
    import types
    from csr_export_bridge import _build_export_bundles
    content = types.SimpleNamespace(
        artifacts=[], narrative="Background about the disease area.", actual_narrative="")
    bundles, _audit = _build_export_bundles(
        {"11.5": content}, types.SimpleNamespace(items=[]), [], [], {"11"})
    assert bundles["11.5"].narrative_md == ""
    assert bundles["11.5"].authoritative is True


def test_discussion_claim_status_is_preserved():
    import types
    from csr_export_bridge import discussion_claims
    bundle = types.SimpleNamespace(
        validated_claims=[{
            "text": "Efficacy findings are limited to the validated analyses.",
            "evidence_ids": ["T-1"], "evidence_state": "OBSERVED", "confidence": 0.9,
        }],
        review_claims=[{"text": "A benefit conclusion needs review.", "evidence_ids": []}],
        rejected_claims=[],
    )
    claims = discussion_claims(bundle)
    assert [c["validation_status"] for c in claims] == ["SUPPORTED", "REVIEW_REQUIRED"]
    assert claims[0]["evidence_ids"] == ["T-1"]
    assert claims[0]["heading_id"] == "13"


def test_final_abbreviation_qa_ignores_ordinary_heading_words():
    import docx
    from csr_export_bridge import _final_text_abbreviation_qa
    path = os.path.join(tempfile.mkdtemp(), "abbr-final.docx")
    document = docx.Document()
    document.add_paragraph("CLINICAL STUDY REPORT")
    document.add_paragraph("BMI remained undefined.")
    document.add_paragraph("AE was reviewed.")
    document.save(path)
    qa = _final_text_abbreviation_qa(
        path, [("AE", "", "review")], {"accepted": ["AE"], "conflicts": ["AE"]})
    assert "CLINICAL" not in qa["undefined_candidates"]
    assert "BMI" in qa["undefined_candidates"]
    assert "AE" in qa["unresolved_definitions_used"]
    assert qa["review_required"] is True


def test_shared_supplement_doi_does_not_override_a_foreign_study_id():
    import fitz
    import study_package_gate as gate
    def pdf(text):
        doc = fitz.open()
        page = doc.new_page()
        y = 72
        for line in text.splitlines():
            page.insert_text((72, y), line[:110])
            y += 16
        raw = doc.tobytes()
        doc.close()
        return raw
    canon = {"id_cores": ["med1202201"], "cover_dois": ["10.1016/s2468-1253(26)00163-9"],
             "investigational_product": "", "indication": "", "_ctx": None}
    same = type("R", (), {"pdf_bytes": pdf(
        "Supplementary appendix\nSupplement to the trial\nhttps://doi.org/10.1016/S2468-1253(26)00163-9"),
        "pages": []})()
    foreign = type("R", (), {"pdf_bytes": pdf(
        "Protocol number: OTHER-999\nSupplementary appendix\nhttps://doi.org/10.1016/S2468-1253(26)00163-9"),
        "pages": []})()
    matched = gate.classify_document(canon, same, source_type="TLF", document_id="t", filename="t.pdf")
    rejected = gate.classify_document(canon, foreign, source_type="TLF", document_id="f", filename="f.pdf")
    assert matched.identity_status == "MATCH"
    assert any(r.startswith("SHARED_SUPPLEMENT_DOI") for r in matched.identity_reasons)
    assert rejected.identity_status == "FOREIGN"


def test_verbatim_title_and_version_date_come_from_protocol_text():
    import fitz
    from csr_builder import _apply_deterministic_identity, _verbatim_protocol_title
    from csr_protocol_dates import extract_protocol_date
    text = "Study Protocol\n\nReal-time use of artificial intelligence (CAD EYE) in Lynch syndrome\n\nVersion 6.0, 02.04.2025\n"
    assert _verbatim_protocol_title(text).startswith("Real-time use")
    assert extract_protocol_date(text) == "02 April 2025"
    doc = fitz.open()
    page_pdf = doc.new_page()
    y = 72
    for line in (
        "Study Protocol",
        "Real-time use of artificial intelligence (CAD EYE) in Lynch syndrome patients",
        "Version 6.0, 02.04.2025",
        "Trial Code:",
        "MED1-202201",
    ):
        page_pdf.insert_text((72, y), line)
        y += 16
    raw = doc.tobytes()
    doc.close()
    page = type("P", (), {"fields": {}, "cover_date": ""})()
    _apply_deterministic_identity(page, type("R", (), {"pdf_bytes": raw, "pages": [], "exports": []})())
    assert page.fields["study_title"].value.startswith("Real-time use")
    assert page.fields["protocol"].value == "MED1-202201"
    assert page.cover_date == "02 April 2025"


def test_running_header_is_not_an_unverified_clinical_claim():
    from csr_claim_audit import classify_claim
    from evidence_registry import EvidenceRegistry
    registry = EvidenceRegistry(items=[], study_id="MED1-202201")
    header = classify_claim({
        "claim_id": "H1", "heading_id": "1", "claim_text": "Trial Code: MED1-202201",
        "validation_status": "UNVERIFIED", "evidence_ids": [],
    }, registry)
    assert header["classification"] == "NON_MATERIAL"
    assert header["disposition"] == "REMOVE_UNSUPPORTED_TEXT"
    sentence = classify_claim({
        "claim_id": "S1", "heading_id": "9.7",
        "claim_text": "No interim analyses are planned.",
        "validation_status": "UNVERIFIED", "evidence_ids": [],
    }, type("R", (), {"items": [type("I", (), {
        "evidence_id": "EV-1", "content": "No interim analyses are planned. The primary analysis is final.",
        "source_document": "protocol.pdf", "source_page": 11, "source_type": "PROTOCOL",
        "evidence_status": "PLANNED", "study_id": "MED1-202201",
    })()], "study_id": "MED1-202201"})())
    assert sentence["classification"] == "MISSING_PROVENANCE"
    assert sentence["disposition"] == "ACCEPT_AS_SUPPORTED"
    assert sentence["evidence_ids"] == ["EV-1"]


def test_abbreviation_punctuation_is_one_meaning_and_sae_is_not():
    from abbreviation_engine import _same_expansion
    assert _same_expansion("high-definition white light", "high-definition white-light", "HD-WL")
    assert _same_expansion(
        "European Society for Gastrointestinal Endoscopy",
        "European Society of Gastrointestinal Endoscopy", "ESGE")
    assert not _same_expansion("serious adverse event", "severe adverse event", "SAE")
    assert not _same_expansion(
        "high-definition white light endoscopy", "high definition white light endoscope", "HD-WLE")


def test_financing_department_is_not_the_legal_sponsor():
    import fitz
    from csr_synopsis import CSRSynopsis, apply_sponsor_resolution
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "16.10 Financing of the Trial")
    page.insert_text((72, 96), "The study is financially sponsored by the Department of Internal Medicine I.")
    raw = doc.tobytes()
    doc.close()
    syn = CSRSynopsis(source_document="protocol.pdf")
    apply_sponsor_resolution(syn, type("R", (), {"pdf_bytes": raw})())
    assert syn.get("sponsor").note == "LEGAL_SPONSOR_UNRESOLVED"
    assert "legal sponsor not identified" in syn.get("sponsor").value.lower()
    assert "Department of Internal Medicine I" in syn.get("sponsor").value


def test_unknown_table_cannot_support_a_section13_conclusion():
    import section13_synthesis as synthesis
    from study_context import Field, StudyContext
    ctx = StudyContext(study_id=Field("MED1-202201", "MED1202201", 1, "Trial Code", 0.9))
    table = type("T", (), {
        "key": "tlf_3_0", "name": "Table", "markdown": "Centre HD-WL CADe adenoma detection rate 69/192",
        "footnote": "", "title": "Table", "summary": "",
    })()
    bundle = synthesis.build_section13(ctx, [table], [], rc=False, use_llm=False)
    text = synthesis.render_section13_markdown(bundle).lower()
    assert "review required" in text
    assert "study-success" not in text
    assert "absence of harm" not in text


def test_supplementary_table_caption_and_missing_page_recovery():
    import fitz
    import csr_assembly
    import tlf_builder
    doc = fitz.open()
    for text in (
        "Supplementary table 3: Detection rate\nA  1/2",
        "Supplementary table 4: Detection by endoscopist\nB  2/3",
    ):
        page = doc.new_page()
        page.insert_text((72, 72), text)
    raw = doc.tobytes()
    positions = tlf_builder._caption_positions(doc)
    doc.close()
    assert [row[0] for row in positions] == [3, 4]
    result = type("R", (), {"pdf_bytes": raw})()
    existing = []
    original = csr_assembly.extract_sn_tables
    try:
        csr_assembly.extract_sn_tables = lambda _r, labels=None: list(labels or [])
        assert csr_assembly.recover_missing_supplementary_tables(
            result, existing) == ["S3", "S4"]
    finally:
        csr_assembly.extract_sn_tables = original


def test_legacy_template_text_cannot_pass_as_supported_study_content():
    from csr_claim_audit import classify_claim
    from evidence_registry import EvidenceRegistry
    registry = EvidenceRegistry(items=[], study_id="MED1-202201")
    template = classify_claim({
        "claim_id": "L1", "heading_id": "", "claim_text": "6 INVESTIGATORS AND STUDY ADMINISTRATIVE STRUCTURE 10",
        "validation_status": "UNVERIFIED", "evidence_ids": [],
    }, registry)
    study = classify_claim({
        "claim_id": "L2", "heading_id": "11.5",
        "claim_text": "The primary endpoint was met in 82% of patients in the investigational arm.",
        "validation_status": "UNVERIFIED", "evidence_ids": [],
    }, registry)
    assert template["classification"] == "TEMPLATE_TEXT"
    assert study["classification"] == "UNVERIFIED"
    assert study["resolution"] == "BLOCK_UNSUPPORTED"


def test_actual_tlf_result_is_rejected_from_methods_heading():
    import types
    from csr_export_bridge import _drop_invalid
    item = types.SimpleNamespace(
        evidence_id="EV-ACTUAL", study_id="STUDY-1",
        source_type="TLF", evidence_status="ACTUAL")
    registry = types.SimpleNamespace(items=[item])
    decisions = {
        "11.5.2.1": {
            "direct_tlf": [{"evidence_id": "EV-ACTUAL"}],
            "direct_protocol": [], "direct_sap": [], "related_evidence": [],
            "rejected_evidence": [],
        }
    }
    _drop_invalid(decisions, registry, "STUDY-1")
    assert decisions["11.5.2.1"]["direct_tlf"] == []
    assert decisions["11.5.2.1"]["rejected_evidence"][0]["reason"] == "WRONG_FACT_STATUS"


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
