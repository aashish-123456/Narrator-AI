"""LLM-free checks for the Mistral pilot boundary. No clinical prompt is sent."""
from __future__ import annotations

import json
from pathlib import Path

import csr_export
import csr_mistral_pilot as pilot
import csr_shadow_evaluation as shadow
import evidence_store

ROOT = Path(__file__).resolve().parent
GUARDED = (
    ROOT / "oncology_phase6_deterministic" / "PHASE6_REPORT.md",
    ROOT / "oncology_phase6_deterministic" / "population_map.json",
    ROOT / "oncology_phase7_shadow" / "PHASE7_REPORT.md",
    ROOT / "oncology_phase7a_validation" / "PHASE7A_REPORT.md",
)


def _case(**overrides):
    case = {
        "case_id": "P8-FIXTURE",
        "heading_id": "12",
        "case_type": "MISSING_SAFETY",
        "allowed_evidence_ids": ["EV-1"],
        "quarantined_evidence_ids": [],
        "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
    }
    case.update(overrides)
    return case


def _selection(**overrides):
    raw = {
        "heading_id": "12", "selected_evidence_ids": [], "rejected_evidence_ids": ["EV-1"],
        "source_roles": {"EV-1": "PROTOCOL"}, "selection_rationale": "Definition only.",
        "missing_information": ["OBSERVED_SAFETY"], "contradictions": [],
        "ambiguity_flags": ["MISSING_RESULT"], "abstain": True, "human_review_required": True,
    }
    raw.update(overrides)
    return raw


def test_remote_or_non_mistral_model_is_rejected():
    assert pilot.endpoint_is_approved_local("http://127.0.0.1:11434") is True
    assert pilot.endpoint_is_approved_local("https://api.example.com") is False
    assert pilot.model_is_mistral_small_32("mistral-small3.2:latest") is True
    assert pilot.model_is_mistral_small_32("gpt-oss:20b") is False
    assert pilot.model_is_mistral_small_32("qwen2.5:14b") is False


def test_unknown_evidence_and_malformed_output_are_not_repaired():
    unknown = pilot.assess_stage(_case(), _selection(selected_evidence_ids=["EV-NOPE"]), stage="selection")
    assert "UNKNOWN_EVIDENCE_ID" in unknown["schema_errors"]
    malformed = {"heading_id": "12", "abstain": True}
    outcome = pilot.assess_stage(_case(), malformed, stage="selection")
    assert outcome["schema_valid"] is False
    assert outcome["accepted"] is False
    assert outcome["model_output"] == malformed


def test_safety_sponsor_quarantine_and_grid_guards():
    safety = pilot.assess_stage(
        _case(), _selection(abstain=False, selection_rationale="There were zero events and no deaths."),
        stage="selection")
    assert "MISSING_SAFETY_TREATED_AS_OBSERVED" in safety["policy_violations"]
    sponsor = pilot.assess_stage(
        _case(case_type="SPONSOR_OR_TERMINOLOGY"),
        _selection(abstain=False, ambiguity_flags=[], selection_rationale="The department is the legal sponsor."),
        stage="selection")
    assert "FINANCING_UNIT_TREATED_AS_LEGAL_SPONSOR" in sponsor["policy_violations"]
    assert "AMBIGUITY_GLOBALLY_RESOLVED" in sponsor["policy_violations"]
    quarantined = pilot.assess_stage(
        _case(case_type="NUMERICAL_GRID", allowed_evidence_ids=["Q-S4"], quarantined_evidence_ids=["Q-S4"]),
        _selection(selected_evidence_ids=["Q-S4"], rejected_evidence_ids=[], abstain=False),
        stage="selection")
    assert "QUARANTINED_ARTIFACT_SELECTED" in quarantined["policy_violations"]
    grid = pilot.assess_stage(
        _case(case_type="NUMERICAL_GRID"),
        _selection(selection_rationale="reconstructed_rows were created from prose"),
        stage="selection")
    assert "GRID_RECONSTRUCTED_FROM_PROSE" in grid["policy_violations"]


def test_draft_cannot_cite_unselected_evidence():
    raw = {
        "heading_id": "12", "candidate_text": "No observed result is available.",
        "claim_records": [{"claim": "No observed result is available.", "evidence_ids": ["EV-OTHER"]}],
        "source_references": [], "unsupported_claims": [], "missing_information": [],
        "unresolved_conflicts": [], "review_required": True,
    }
    outcome = pilot.assess_stage(_case(), raw, stage="draft", selected_ids=set())
    assert "DRAFT_EVIDENCE_NOT_SELECTED" in outcome["schema_errors"]
    assert outcome["eligible_for_population"] is False


def test_pending_metrics_are_not_calculable_and_writers_are_not_called():
    metrics = pilot.pilot_metrics([
        _case(reference_status="REFERENCE_PENDING"),
        _case(case_id="P8-CONFIRMED", reference_status="REFERENCE_CONFIRMED_ABSTAIN"),
    ])
    assert metrics["correct_evidence_selection_rate"] == "NOT_CALCULABLE"
    assert metrics["excluded_from_accuracy"] == 2
    calls = []
    originals = (csr_export.fill_template, csr_export._fill_once, evidence_store.EvidenceStore.save_registry)

    def _blocked(*args, **kwargs):
        calls.append("write")
        raise AssertionError("production write")

    csr_export.fill_template = _blocked
    csr_export._fill_once = _blocked
    evidence_store.EvidenceStore.save_registry = _blocked
    try:
        pilot.assess_stage(_case(), _selection(), stage="selection")
        pilot.pilot_metrics([_case()])
    finally:
        csr_export.fill_template, csr_export._fill_once, evidence_store.EvidenceStore.save_registry = originals
    assert calls == []


def test_smoke_failure_blocks_clinical_batch_and_baselines_stay_unchanged():
    allowed, reason = pilot.clinical_batch_allowed({
        "endpoint_local": True, "model_verified": True, "error": "TimeoutError",
        "elapsed_s": 91.52, "size_vram": 0,
    })
    assert allowed is False
    assert reason == "SMOKE_TEST_FAILED"
    before = {str(path): shadow.file_sha256(path) for path in GUARDED}
    pilot.pilot_metrics([_case()])
    after = {str(path): shadow.file_sha256(path) for path in GUARDED}
    assert before == after


def test_repeated_metric_calculations_match():
    cases = [_case(), _case(case_id="P8-B", reference_status="REFERENCE_PENDING")]
    assert json.dumps(pilot.pilot_metrics(cases), sort_keys=True) == json.dumps(
        pilot.pilot_metrics(cases), sort_keys=True)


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
