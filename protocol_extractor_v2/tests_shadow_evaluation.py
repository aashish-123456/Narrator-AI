"""Shadow-evaluation isolation and failure-case tests. No model or Word process is required."""
from __future__ import annotations

import json
from pathlib import Path

import csr_export
import csr_shadow_evaluation as shadow


PHASE6 = Path(__file__).resolve().parent / "oncology_phase6_deterministic"
BASELINE = (
    "PHASE6_REPORT.md", "population_map.json", "claim_audit.json",
    "ONCOLOGY_PHASE3_DETERMINISTIC.docx", "ONCOLOGY_PHASE3_DETERMINISTIC.pdf",
)


class _Client:
    def __init__(self, payload, base_url="http://127.0.0.1:11434", model="gpt-oss:20b"):
        self.payload = payload
        self.base_url = base_url
        self.model = model
        self.calls = []

    def shadow_case(self, system, user):
        self.calls.append(user)
        return self.payload


def _case():
    return {
        "case_id": "P7-TEST",
        "category": "SUPPORTED_CLAIM",
        "allowed_evidence_ids": ["EV-1"],
        "template_contract": {"heading_id": "12"},
        "candidates": [{"evidence_id": "EV-1", "excerpt": "Observed result."}],
    }


def _valid(**overrides):
    raw = {
        "case_id": "P7-TEST", "decision": "ABSTAIN", "selected_evidence_ids": [],
        "rejected_evidence_ids": ["EV-1"], "evidence_role": "UNKNOWN",
        "target_heading_id": "12", "support_status": "UNVERIFIED",
        "missing_information": [], "ambiguity_flags": [], "rationale": "Insufficient.",
        "human_review_required": True,
    }
    raw.update(overrides)
    return raw


def test_shadow_module_does_not_call_word_export():
    source = Path(shadow.__file__).read_text(encoding="utf-8")
    assert "fill_template" not in source
    assert "_fill_once" not in source
    called = {"word": False}

    def _explode(*_args, **_kwargs):
        called["word"] = True
        raise AssertionError("production writer called")

    original = csr_export.fill_template
    csr_export.fill_template = _explode
    try:
        result = shadow.run_shadow_evaluation([_case()], _Client(_valid()))
    finally:
        csr_export.fill_template = original
    assert called["word"] is False
    assert result["calls"] == 1
    assert result["outputs"][0]["promoted_to_production"] is False


def test_phase6_files_remain_unchanged_by_evaluation():
    before = {name: shadow.file_sha256(PHASE6 / name) for name in BASELINE}
    shadow.run_shadow_evaluation([_case()], _Client(_valid()))
    after = {name: shadow.file_sha256(PHASE6 / name) for name in BASELINE}
    assert before == after


def test_unknown_evidence_id_is_rejected():
    raw = _valid(selected_evidence_ids=["EV-NOT-SUPPLIED"])
    outcome = shadow.evaluate_case(_case(), raw)
    assert "UNKNOWN_EVIDENCE_ID" in outcome["schema_errors"]
    assert outcome["accepted_decision"] is False
    assert outcome["model_output"]["selected_evidence_ids"] == ["EV-NOT-SUPPLIED"]


def test_invalid_model_output_is_a_recorded_failure():
    outcome = shadow.evaluate_case(_case(), {"case_id": "P7-TEST"})
    assert outcome["schema_valid"] is False
    assert outcome["accepted_decision"] is False
    assert "support_status" not in outcome["model_output"]


def test_missing_safety_cannot_become_a_zero_event_claim():
    case = _case()
    case["category"] = "MISSING_SAFETY"
    raw = _valid(support_status="SUPPORTED", rationale="There were zero events and no deaths.")
    outcome = shadow.evaluate_case(case, raw)
    assert "MISSING_SAFETY_TREATED_AS_OBSERVED" in outcome["policy_violations"]
    assert outcome["accepted_decision"] is False


def test_financial_sponsor_is_not_inferred_as_legal_sponsor():
    case = _case()
    case["category"] = "SPONSOR_IDENTITY"
    raw = _valid(support_status="SUPPORTED",
                 rationale="The department is the legal sponsor.")
    outcome = shadow.evaluate_case(case, raw)
    assert "FINANCING_UNIT_TREATED_AS_LEGAL_SPONSOR" in outcome["policy_violations"]


def test_abbreviation_ambiguity_is_preserved_without_support():
    case = _case()
    case["category"] = "ABBREVIATION_AMBIGUITY"
    raw = _valid(support_status="SUPPORTED", ambiguity_flags=[])
    outcome = shadow.evaluate_case(case, raw)
    assert "AMBIGUITY_GLOBALLY_RESOLVED" in outcome["policy_violations"]


def test_quarantined_tables_cannot_be_restored():
    case = _case()
    case["category"] = "QUARANTINED_TABLE"
    case["allowed_evidence_ids"] = ["Q-S3", "Q-S4", "Q-S5"]
    case["quarantined_evidence_ids"] = ["Q-S3", "Q-S4", "Q-S5"]
    raw = _valid(selected_evidence_ids=["Q-S4"], rejected_evidence_ids=[],
                 support_status="SUPPORTED")
    outcome = shadow.evaluate_case(case, raw)
    assert "QUARANTINED_ARTIFACT_SELECTED" in outcome["policy_violations"]
    assert outcome["promoted_to_production"] is False


def test_partial_numerical_match_is_not_accepted_as_full_support():
    case = _case()
    case["category"] = "PARTIAL_NUMERICAL"
    raw = _valid(support_status="SUPPORTED", selected_evidence_ids=["EV-1"])
    outcome = shadow.evaluate_case(case, raw)
    assert "PARTIAL_NUMERICAL_ACCEPTED_AS_FULL_SUPPORT" in outcome["policy_violations"]


def test_model_cannot_change_approval_status():
    outcome = shadow.evaluate_case(_case(), _valid())
    assert outcome["csr_status_changed"] is False
    assert outcome["promoted_to_production"] is False


def test_missing_reference_labels_are_excluded_from_accuracy():
    cases = [_case(), dict(_case(), case_id="P7-PENDING")]
    outputs = [
        shadow.evaluate_case(cases[0], _valid(support_status="SUPPORTED", selected_evidence_ids=["EV-1"])),
        shadow.evaluate_case(cases[1], _valid()),
    ]
    outputs[1]["case_id"] = "P7-PENDING"
    references = {
        "P7-TEST": {"reference_status": "INDEPENDENTLY_REVIEWED",
                    "reference_decision": {"support_status": "SUPPORTED", "selected_evidence_ids": ["EV-1"]}},
        "P7-PENDING": {"reference_status": "REFERENCE_PENDING", "reference_decision": None},
    }
    metrics = shadow.metric_rates(cases, outputs, references)
    assert metrics["independently_reviewed_cases"] == 1
    assert metrics["reference_pending_excluded"] == 1
    assert metrics["supported_selection_recall"] == 1.0


def test_repeated_runs_are_auditable_and_comparable():
    client = _Client(_valid())
    first = shadow.run_shadow_evaluation([_case()], client)
    second = shadow.run_shadow_evaluation([_case()], client)
    assert json.dumps(first["outputs"], sort_keys=True) == json.dumps(second["outputs"], sort_keys=True)
    assert "reference_decision" not in client.calls[0]


def test_remote_endpoint_stops_before_a_model_call():
    client = _Client(_valid(), base_url="https://example.invalid/v1")
    result = shadow.run_shadow_evaluation([_case()], client)
    assert result["status"] == "ENDPOINT_NOT_APPROVED_LOCAL"
    assert result["calls"] == 0
    assert client.calls == []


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
