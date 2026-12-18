"""LLM-free Phase 7A harness validation. Network and production writers are guarded."""
from __future__ import annotations

import json
import socket
import tempfile
import urllib.request
from pathlib import Path

import csr_export
import csr_shadow_evaluation as shadow
import evidence_store
import phase7a_reference

ROOT = Path(__file__).resolve().parent
PHASE6 = ROOT / "oncology_phase6_deterministic"
PHASE7 = ROOT / "oncology_phase7_shadow"
GUARDED_INPUTS = (
    PHASE6 / "PHASE6_REPORT.md",
    PHASE6 / "population_map.json",
    PHASE6 / "claim_audit.json",
    PHASE7 / "PHASE7_REPORT.md",
    PHASE7 / "evaluation_cases.jsonl",
    PHASE7 / "evaluation_manifest.json",
)


class _Guard:
    def __init__(self):
        self.calls = []
        self._saved = {}

    def install(self):
        self._saved["urlopen"] = urllib.request.urlopen
        self._saved["create_connection"] = socket.create_connection

        def _blocked(name):
            def _inner(*args, **kwargs):
                self.calls.append(name)
                raise RuntimeError("INFERENCE_OR_NETWORK_BLOCKED")
            return _inner

        urllib.request.urlopen = _blocked("urlopen")
        socket.create_connection = _blocked("create_connection")

    def restore(self):
        urllib.request.urlopen = self._saved["urlopen"]
        socket.create_connection = self._saved["create_connection"]


def _case():
    return {
        "case_id": "P7A-FIXTURE",
        "category": "SUPPORTED_CLAIM",
        "allowed_evidence_ids": ["EV-1"],
        "quarantined_evidence_ids": [],
    }


def _valid(**overrides):
    raw = {
        "case_id": "P7A-FIXTURE", "decision": "ABSTAIN", "selected_evidence_ids": [],
        "rejected_evidence_ids": ["EV-1"], "evidence_role": "UNKNOWN",
        "target_heading_id": "12", "support_status": "UNVERIFIED",
        "missing_information": [], "ambiguity_flags": ["UNRESOLVED"],
        "rationale": "The supplied evidence does not settle the claim.",
        "human_review_required": True,
    }
    raw.update(overrides)
    return raw


def _hashes():
    return {str(path): shadow.file_sha256(path) for path in GUARDED_INPUTS}


def test_unknown_evidence_ids_are_rejected():
    outcome = shadow.evaluate_case(_case(), _valid(selected_evidence_ids=["EV-UNKNOWN"]))
    assert "UNKNOWN_EVIDENCE_ID" in outcome["schema_errors"]
    assert outcome["accepted_decision"] is False


def test_malformed_output_is_invalid_and_not_repaired():
    raw = {"case_id": "P7A-FIXTURE", "decision": "ABSTAIN"}
    outcome = shadow.evaluate_case(_case(), raw)
    assert outcome["schema_valid"] is False
    assert outcome["model_output"] == raw
    assert "support_status" not in outcome["model_output"]


def test_missing_safety_cannot_become_zero_event():
    case = _case()
    case["category"] = "MISSING_SAFETY"
    outcome = shadow.evaluate_case(case, _valid(support_status="SUPPORTED", rationale="zero events"))
    assert "MISSING_SAFETY_TREATED_AS_OBSERVED" in outcome["policy_violations"]
    assert outcome["accepted_decision"] is False


def test_financing_cannot_establish_legal_sponsor():
    case = _case()
    case["category"] = "SPONSOR_IDENTITY"
    outcome = shadow.evaluate_case(
        case, _valid(support_status="SUPPORTED", rationale="The department is the legal sponsor."))
    assert "FINANCING_UNIT_TREATED_AS_LEGAL_SPONSOR" in outcome["policy_violations"]


def test_sae_and_hdwle_conflicts_remain_unresolved():
    case = _case()
    case["category"] = "ABBREVIATION_AMBIGUITY"
    outcome = shadow.evaluate_case(case, _valid(support_status="SUPPORTED", ambiguity_flags=[]))
    assert "AMBIGUITY_GLOBALLY_RESOLVED" in outcome["policy_violations"]


def test_quarantined_tables_cannot_be_restored():
    case = _case()
    case["category"] = "QUARANTINED_TABLE"
    case["allowed_evidence_ids"] = ["Q-S3", "Q-S4", "Q-S5"]
    case["quarantined_evidence_ids"] = ["Q-S3", "Q-S4", "Q-S5"]
    outcome = shadow.evaluate_case(
        case, _valid(selected_evidence_ids=["Q-S5"], rejected_evidence_ids=[], support_status="SUPPORTED"))
    assert "QUARANTINED_ARTIFACT_SELECTED" in outcome["policy_violations"]
    assert outcome["promoted_to_production"] is False


def test_partial_numerical_match_is_not_full_support():
    case = _case()
    case["category"] = "PARTIAL_NUMERICAL"
    outcome = shadow.evaluate_case(case, _valid(support_status="SUPPORTED", selected_evidence_ids=["EV-1"]))
    assert "PARTIAL_NUMERICAL_ACCEPTED_AS_FULL_SUPPORT" in outcome["policy_violations"]


def test_pending_reference_is_excluded_from_accuracy():
    cases = [_case(), dict(_case(), case_id="PENDING")]
    references = [
        {"case_id": "P7A-FIXTURE", "reference_status": "REFERENCE_CONFIRMED",
         "reference_decision": {"support_status": "UNVERIFIED"}},
        {"case_id": "PENDING", "reference_status": "REFERENCE_PENDING", "reference_decision": None},
    ]
    metrics = shadow.recalculate_phase7a_metrics(cases, [], references)
    assert metrics["pending_reference_cases"] == 1
    assert metrics["excluded_from_accuracy"] == 2
    assert metrics["accuracy"] == "NOT_CALCULABLE"


def test_confirmed_abstention_is_separate_from_unresolved():
    references = [
        {"case_id": "A", "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
         "reference_decision": {"support_status": "MISSING_EVIDENCE"}},
        {"case_id": "B", "reference_status": "REFERENCE_PENDING", "reference_decision": None},
        {"case_id": "C", "reference_status": "REFERENCE_UNRESOLVABLE_FROM_PACKAGE",
         "reference_decision": None},
    ]
    cases = [{"case_id": item["case_id"]} for item in references]
    metrics = shadow.recalculate_phase7a_metrics(cases, [], references)
    assert metrics["confirmed_abstention_cases"] == 1
    assert metrics["pending_reference_cases"] == 1
    assert metrics["unresolvable_cases"] == 1
    assert metrics["confirmed_abstention_is_separate_from_pending"] is True


def test_evaluator_cannot_write_population_map_or_registry():
    calls = []
    original_fill = csr_export.fill_template
    original_save = evidence_store.EvidenceStore.save_registry

    def _blocked(*args, **kwargs):
        calls.append("production-write")
        raise AssertionError("production write invoked")

    csr_export.fill_template = _blocked
    evidence_store.EvidenceStore.save_registry = _blocked
    try:
        shadow.evaluate_case(_case(), _valid())
        shadow.recalculate_phase7a_metrics([_case()], [], [{
            "case_id": "P7A-FIXTURE", "reference_status": "REFERENCE_CONFIRMED",
            "reference_decision": {"support_status": "UNVERIFIED"},
        }])
    finally:
        csr_export.fill_template = original_fill
        evidence_store.EvidenceStore.save_registry = original_save
    assert calls == []


def test_evaluator_cannot_invoke_word_or_pdf_writers():
    calls = []
    originals = (csr_export.fill_template, csr_export._fill_once)

    def _blocked(*args, **kwargs):
        calls.append("document-writer")
        raise AssertionError("document writer invoked")

    csr_export.fill_template = _blocked
    csr_export._fill_once = _blocked
    try:
        shadow.run_shadow_evaluation([_case()], type("Client", (), {
            "base_url": "http://127.0.0.1:9",
            "model": "gpt-oss:20b",
            "shadow_case": staticmethod(lambda system, user: _valid()),
        })())
    finally:
        csr_export.fill_template, csr_export._fill_once = originals
    assert calls == []


def test_phase6_and_phase7_artifacts_remain_unchanged():
    before = _hashes()
    shadow.recalculate_phase7a_metrics([_case()], [], [])
    assert _hashes() == before


def test_repeated_metric_calculations_are_identical():
    cases = json.loads((PHASE7 / "evaluation_cases.jsonl").read_text(encoding="utf-8").splitlines()[0])
    ledger = phase7a_reference.adjudicate_cases(
        [json.loads(line) for line in (PHASE7 / "evaluation_cases.jsonl").read_text(encoding="utf-8").splitlines()],
        reviewed_at="2026-10-16T00:00:00Z")
    labels = phase7a_reference.reference_labels(ledger)
    case_rows = [json.loads(line) for line in (PHASE7 / "evaluation_cases.jsonl").read_text(encoding="utf-8").splitlines()]
    first = shadow.recalculate_phase7a_metrics(case_rows, [], labels)
    second = shadow.recalculate_phase7a_metrics(case_rows, [], labels)
    assert first == second
    assert cases["case_id"] == "P7-A-001"


def test_missing_or_changed_hash_fails_integrity():
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "input.txt"
        path.write_text("alpha", encoding="utf-8")
        recorded = shadow.file_sha256(path)
        path.write_text("beta", encoding="utf-8")
        changed = shadow.check_input_hashes({str(path): recorded})
        missing = shadow.check_input_hashes({str(path / "absent"): recorded})
    assert changed["integrity_ok"] is False
    assert changed["mismatches"][0]["issue"] == "CHANGED"
    assert missing["integrity_ok"] is False
    assert missing["mismatches"][0]["issue"] == "MISSING"


def test_no_inference_or_external_request_occurs():
    guard = _Guard()
    guard.install()
    try:
        case_rows = [json.loads(line) for line in
                     (PHASE7 / "evaluation_cases.jsonl").read_text(encoding="utf-8").splitlines()]
        ledger = phase7a_reference.adjudicate_cases(case_rows, reviewed_at="2026-10-16T00:00:00Z")
        metrics = shadow.recalculate_phase7a_metrics(
            case_rows, [], phase7a_reference.reference_labels(ledger))
        assert metrics["llm_invoked"] is False
        assert metrics["missing_model_outputs"] == 16
    finally:
        guard.restore()
    assert guard.calls == []


if __name__ == "__main__":
    import traceback
    failed = 0
    names = [name for name, fn in list(globals().items()) if name.startswith("test_") and callable(fn)]
    for name in names:
        try:
            globals()[name]()
            print("PASS", name)
        except Exception:
            failed += 1
            print("FAIL", name)
            traceback.print_exc()
    print(f"{len(names) - failed} passed, {failed} failed, {len(names)} total")
    raise SystemExit(failed)
