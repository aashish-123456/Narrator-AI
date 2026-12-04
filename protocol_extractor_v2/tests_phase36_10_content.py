"""Synthetic evidence-to-renderer contract. Does not call a model or Word."""
from __future__ import annotations

import hashlib
from pathlib import Path

import csr_section_package as package
import study_package_gate as gate
import tests_regression as regression

ROOT = Path(__file__).resolve().parent
BRIDGE = ROOT / "pip_bridge.py"
TEMPLATE = Path(r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_Version 2.0.doc")
BRIDGE_HASH = "249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec"
TEMPLATE_HASH = "c2434c646ca4441b06bb0735ead8d1a00e85da8d3fc3bf782dc8f0747875dd77"
PDF = ROOT / "phase36_10_acceptance" / "synthetic_csr" / "SYN-P3610_b.pdf"


def _docs():
    study = package.STUDY_ID
    protocol = (
        "SYNTHETIC FIXTURE — not a clinical study\n"
        f"Protocol Number: {study}\n"
        f"{package.STATEMENT}\n"
        "Mean age was 64 years.\n"
        "Mean age was 70 years.\n"
    )
    sap = f"Statistical Analysis Plan\nProtocol Number: {study}\nAnalysis of the synthetic endpoint.\n"
    tlf = f"Table 14.1 Synthetic counts\nStudy {study}\nArm A {package.TABLE_VALUE}. SYNTHETIC FIXTURE.\n"
    return [
        regression._doc("protocol", "synthetic_protocol.pdf", protocol),
        regression._doc("sap", "synthetic_sap.pdf", sap),
        regression._doc("tlf", "synthetic_tlf.pdf", tlf),
    ]


def _foreign():
    return {
        "evidence_id": "EV-FOREIGN",
        "study_id": package.FOREIGN_STUDY,
        "heading_numbers": ["8"],
        "full_text": f"Protocol Number: {package.FOREIGN_STUDY}",
        "document_name": "foreign_sap.pdf",
        "page_number": 1,
        "extraction_status": "PARSED",
    }


def _built():
    return package.build_section_package(_docs(), foreign_rows=[_foreign()])


def _stage(built, heading):
    return next(row["coverage_stage"] for row in built["sections"] if row["heading_number"] == heading)


def test_statement_and_identifier_are_drafted_for_section_8():
    built = _built()
    assert built["study_id"] == package.STUDY_ID
    assert _stage(built, "8") == "AWAITING_REVIEWER"
    text = "\n".join(built["inserted_text"])
    assert package.STATEMENT in text
    assert package.STUDY_ID in text
    assert "Draft, not approved." in text
    print("PASS test_statement_and_identifier_are_drafted_for_section_8")


def test_table_value_is_a_grid_under_efficacy():
    built = _built()
    inputs = package.render_inputs(built)
    assert _stage(built, "11.5") == "AWAITING_REVIEWER"
    assert len(inputs["tlf_items"]) == 1
    assert package.TABLE_VALUE in inputs["tlf_items"][0].markdown
    assert inputs["tlf_items"][0].section == "11.5"
    assert inputs["section_bundles"]["11.5"].validation_status == "DRAFT"
    print("PASS test_table_value_is_a_grid_under_efficacy")


def test_traceability_keeps_source_identity():
    built = _built()
    statement = next(row for row in built["evidence"] if row["evidence_id"] == "EV-PROTOCOL-STATEMENT")
    table = next(row for row in built["evidence"] if row["evidence_id"] == "EV-TLF-TABLE" and "Arm A" in row["full_text"])
    assert statement["document_name"] == "synthetic_protocol.pdf"
    assert statement["page_number"] == 1
    assert table["document_name"] == "synthetic_tlf.pdf"
    assert table["page_number"] == 1
    assert built["content_version"]
    print("PASS test_traceability_keeps_source_identity")


def test_foreign_conflict_and_missing_stay_out_of_the_draft():
    built = _built()
    inserted = "\n".join(built["inserted_text"])
    assert "EV-FOREIGN" in built["foreign_excluded"]
    assert package.FOREIGN_STUDY not in inserted
    assert "ELCA-1016" not in inserted
    assert _stage(built, "11.2") == "INSUFFICIENT_OR_CONTRADICTORY"
    assert "64" not in inserted and "70" not in inserted
    assert _stage(built, "12.1") == "EVIDENCE_NOT_FOUND"
    assert "0 events" not in inserted.lower()
    print("PASS test_foreign_conflict_and_missing_stay_out_of_the_draft")


def test_incomplete_extraction_and_shell_do_not_pass():
    incomplete = package.build_section_package(_docs(), extraction_complete=False)
    decision = package.decide(incomplete)
    assert "EXTRACTION_FAILED" in decision["blocking_stages"]
    assert decision["content_complete"] is False
    assert decision["populated"] is False
    shell = package.decide(_built(), rendered_text="Clinical Study Report template")
    assert shell["classification"] == "SHELL"
    assert shell["content_complete"] is False
    print("PASS test_incomplete_extraction_and_shell_do_not_pass")


def test_repeat_build_has_one_table_and_population_stays_closed():
    first = package.render_inputs(_built())
    second = package.render_inputs(_built())
    assert first["objectives"].markdown == second["objectives"].markdown
    assert first["tlf_items"][0].markdown == second["tlf_items"][0].markdown
    assert len(first["tlf_items"]) == 1
    assert first["accepted_for_population"] is False
    assert first["populated"] is False
    blocked = package.decide(_built())
    assert blocked["classification"] == "BLOCKED"
    assert blocked["accepted_for_population"] is False
    print("PASS test_repeat_build_has_one_table_and_population_stays_closed")


def test_foreign_package_cannot_generate_and_hashes_hold():
    docs = _docs()
    foreign = regression._doc("sap", "foreign_sap.pdf", f"Protocol Number: {package.FOREIGN_STUDY}\n")
    assessment = gate.assess_package(docs[:1] + [foreign, docs[2]], required_types=("sap", "tlf"))
    allowed, _reason = assessment.can_generate()
    assert allowed is False
    assert hashlib.sha256(BRIDGE.read_bytes()).hexdigest() == BRIDGE_HASH
    assert hashlib.sha256(TEMPLATE.read_bytes()).hexdigest() == TEMPLATE_HASH
    print("PASS test_foreign_package_cannot_generate_and_hashes_hold")


def test_rendered_pdf_contains_the_synthetic_claims():
    import fitz
    if not PDF.exists():
        raise AssertionError(f"missing rendered PDF: {PDF}")
    document = fitz.open(PDF)
    text = "\n".join(page.get_text("text") for page in document)
    document.close()
    assert package.STUDY_ID in text
    assert package.STATEMENT in text
    assert package.TABLE_VALUE in text
    assert "Draft, not approved." in text
    assert package.FOREIGN_STUDY not in text
    assert "ELCA-1016" not in text
    assert "Mean age" not in text
    assert "<p " not in text
    assert "0 events" not in text.lower()
    print("PASS test_rendered_pdf_contains_the_synthetic_claims")


def _main():
    tests = [
        test_statement_and_identifier_are_drafted_for_section_8,
        test_table_value_is_a_grid_under_efficacy,
        test_traceability_keeps_source_identity,
        test_foreign_conflict_and_missing_stay_out_of_the_draft,
        test_incomplete_extraction_and_shell_do_not_pass,
        test_repeat_build_has_one_table_and_population_stays_closed,
        test_foreign_package_cannot_generate_and_hashes_hold,
        test_rendered_pdf_contains_the_synthetic_claims,
    ]
    failed = 0
    for test in tests:
        try:
            test()
        except Exception as exc:
            failed += 1
            print("FAIL", test.__name__, type(exc).__name__, exc)
    print(f"{len(tests) - failed} passed, {failed} failed, {len(tests)} total")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    _main()
