"""Checkpoint and validation tests for the CPU-batched queue. No model is contacted."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import csr_cpu_batched_assembly as batch
import csr_export
import csr_shadow_evaluation as shadow
import evidence_store

ROOT = Path(__file__).resolve().parent
GUARDED = (
    ROOT / "oncology_phase6_deterministic" / "PHASE6_REPORT.md",
    ROOT / "oncology_phase6_deterministic" / "population_map.json",
    ROOT / "oncology_phase7_shadow" / "PHASE7_REPORT.md",
    ROOT / "oncology_phase7a_validation" / "PHASE7A_REPORT.md",
    ROOT / "oncology_phase8_mistral_pilot" / "PHASE8_PILOT_REPORT.md",
)


def _unit(task="select", **overrides):
    evidence = overrides.pop("allowed_evidence_ids", ["EV-1"])
    unit = {
        "heading_id": "12",
        "task": task,
        "allowed_evidence_ids": evidence,
        "quarantined_evidence_ids": [],
        "clinical_rule": "",
        "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
        "prompt_version": batch.SELECT_SCHEMA,
        "configuration": {"num_predict": 16, "num_ctx": 512},
        "input_hash": "abc",
    }
    unit.update(overrides)
    unit["unit_id"] = batch.stable_unit_id(unit["heading_id"], unit["task"], unit["allowed_evidence_ids"])
    return unit


def _selection(**overrides):
    raw = {
        "heading_id": "12", "selected_evidence_ids": [], "rejected_evidence_ids": ["EV-1"],
        "source_roles": {"EV-1": "PROTOCOL"}, "missing_information": ["OBSERVED_SAFETY"],
        "contradictions": [], "abstain": True,
    }
    raw.update(overrides)
    return raw


def _paths(directory: Path):
    return directory / "checkpoint.json", directory / "events.jsonl"


def test_stable_id_is_independent_of_list_position():
    left = batch.stable_unit_id("12", "select", ["EV-2", "EV-1"])
    right = batch.stable_unit_id("12", "select", ["EV-1", "EV-2"])
    assert left == right
    assert left != batch.stable_unit_id("13", "select", ["EV-1", "EV-2"])


def test_resume_skips_completed_units_and_keeps_their_output():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        checkpoint, events = _paths(root)
        calls = []

        def infer(unit):
            calls.append(unit["unit_id"])
            return _selection()

        first, second = _unit(), _unit(heading_id="14", task="select")
        batch.run_queue([first], infer, checkpoint, events)
        batch.run_queue([first, second], infer, checkpoint, events)
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))["units"]
        assert calls == [first["unit_id"], second["unit_id"]]
        assert saved[first["unit_id"]]["status"] == "COMPLETED"
        assert saved[first["unit_id"]]["output"]["abstain"] is True


def test_timeout_preserves_completed_work_and_does_not_retry():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        checkpoint, events = _paths(root)
        seen = []

        def infer(unit):
            seen.append(unit["heading_id"])
            if unit["heading_id"] == "14":
                raise TimeoutError("stopped")
            return _selection()

        batch.run_queue([_unit(), _unit(heading_id="14"), _unit(heading_id="15")], infer, checkpoint, events)
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))["units"]
        assert saved[_unit()["unit_id"]]["status"] == "COMPLETED"
        assert saved[_unit(heading_id="14")["unit_id"]]["status"] == "BLOCKED"
        assert _unit(heading_id="15")["unit_id"] not in saved
        batch.run_queue([_unit(), _unit(heading_id="14")], infer, checkpoint, events)
        assert seen == ["12", "14"]


def test_partial_response_and_unknown_id_are_not_completed():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        checkpoint, events = _paths(root)
        batch.run_queue([_unit()], lambda unit: "truncated", checkpoint, events)
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))["units"]
        assert saved[_unit()["unit_id"]]["status"] == "VALIDATION_FAILED"
        checkpoint.unlink()
        events.write_text("", encoding="utf-8")
        batch.run_queue([_unit()], lambda unit: _selection(selected_evidence_ids=["EV-UNKNOWN"]), checkpoint, events)
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))["units"]
        assert "UNKNOWN_EVIDENCE_ID" in saved[_unit()["unit_id"]]["reason"]
        assert saved[_unit()["unit_id"]]["status"] == "VALIDATION_FAILED"


def test_clinical_guards_block_population():
    safety = _unit(clinical_rule="MISSING_SAFETY")
    sponsor = _unit(clinical_rule="SPONSOR")
    grid = _unit(clinical_rule="PARTIAL_NUMERICAL", quarantined_evidence_ids=["Q-S4"],
                 allowed_evidence_ids=["Q-S4", "EV-1"])
    assert "MISSING_SAFETY_TREATED_AS_OBSERVED" in batch.policy_violations(
        safety, _selection(abstain=False, missing_information=["zero events"]))
    assert "FINANCING_UNIT_TREATED_AS_LEGAL_SPONSOR" in batch.policy_violations(
        sponsor, _selection(abstain=False, missing_information=["The department is the legal sponsor"]))
    assert "QUARANTINED_ARTIFACT_SELECTED" in batch.policy_violations(
        grid, _selection(selected_evidence_ids=["Q-S4"], abstain=False))
    assert "PARTIAL_NUMERICAL_ACCEPTED_AS_FULL_SUPPORT" in batch.policy_violations(
        grid, _selection(support_status="SUPPORTED"))


def test_changed_checkpoint_hash_blocks_resume():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        checkpoint, events = _paths(root)
        unit = _unit()
        batch.run_queue([unit], lambda unit: _selection(), checkpoint, events)
        data = json.loads(checkpoint.read_text(encoding="utf-8"))
        data["units"][unit["unit_id"]]["output"]["abstain"] = False
        checkpoint.write_text(json.dumps(data), encoding="utf-8")
        calls = []
        batch.run_queue([unit], lambda unit: calls.append(unit) or _selection(), checkpoint, events)
        assert calls == []
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))["units"][unit["unit_id"]]
        assert saved["status"] == "BLOCKED"
        assert saved["checkpoint_error"] == "OUTPUT_HASH_MISMATCH"


def test_smoke_failure_blocks_clinical_work_and_writers_stay_idle():
    allowed, reason = batch.smoke_allows_clinical({"error": "TimeoutError", "completed": False})
    assert allowed is False and reason == "SMOKE_TEST_FAILED"
    before = {str(path): shadow.file_sha256(path) for path in GUARDED}
    calls = []
    originals = (csr_export.fill_template, csr_export._fill_once, evidence_store.EvidenceStore.save_registry)

    def _blocked(*args, **kwargs):
        calls.append("write")
        raise AssertionError("production write")

    csr_export.fill_template = _blocked
    csr_export._fill_once = _blocked
    evidence_store.EvidenceStore.save_registry = _blocked
    try:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            batch.run_queue([_unit()], lambda unit: _selection(), *_paths(root))
    finally:
        csr_export.fill_template, csr_export._fill_once, evidence_store.EvidenceStore.save_registry = originals
    assert calls == []
    assert {str(path): shadow.file_sha256(path) for path in GUARDED} == before


def test_merge_without_validated_drafts_is_not_population_eligible():
    units = [_unit(task="draft", requires_model=True)]
    merged = batch.merge_candidate_map(units, {"units": {}})
    assert merged["narratives"] == []
    assert merged["eligible_for_population"] is False
    assert "NO_VALIDATED_MODEL_UNITS" in merged["critical_blockers"]
    assert "Q-S3" in merged["quarantined_evidence_excluded"]


def test_section_assembly_uses_only_completed_drafts_in_order():
    units = [_unit(task="draft", heading_id="9"), _unit(task="draft", heading_id="12")]
    checkpoint = {"units": {
        units[1]["unit_id"]: {"status": "COMPLETED", "output": {"candidate_text": "Second"}},
        units[0]["unit_id"]: {"status": "COMPLETED", "output": {"candidate_text": "First"}},
    }}
    assert [item["text"] for item in batch.assemble_completed(units, checkpoint)] == ["First", "Second"]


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
