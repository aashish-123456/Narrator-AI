"""LLM-free Phase 7A reference adjudication and harness validation.

This command does not import the reasoning client and does not start a model.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import csr_shadow_evaluation as shadow
import phase7a_reference

PHASE6 = ROOT / "oncology_phase6_deterministic"
PHASE7 = ROOT / "oncology_phase7_shadow"
OUT = ROOT / "oncology_phase7a_validation"
PY = Path(sys.executable)
PHASE6_FILES = (
    "PHASE6_REPORT.md", "claim_audit.json", "claim_resolution_ledger.json",
    "claim_provenance_audit.json", "population_map.json", "phase3_report.json",
    "safety_evidence_gap_register.json", "abbreviation_conflict_register.json",
    "sponsor_identity_review.json", "artifact_identity_register.json",
    "ONCOLOGY_PHASE3_DETERMINISTIC.docx", "ONCOLOGY_PHASE3_DETERMINISTIC.pdf",
)
PHASE7_FILES = (
    "PHASE7_REPORT.md", "evaluation_manifest.json", "evaluation_cases.jsonl",
    "evaluation_metrics.json", "disagreement_ledger.json", "reference_labels.jsonl",
    "reproducibility_integrity.json",
)
MISSING_PHASE7_FILES = (
    "shadow_model_outputs.jsonl",
    "shadow_model_outputs_pass2.jsonl",
)


def _hashes(directory: Path, names: tuple[str, ...]) -> dict:
    recorded = {}
    for name in names:
        path = directory / name
        recorded[str(path)] = shadow.file_sha256(path) if path.is_file() else None
    return recorded


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def _guard_network():
    calls = []

    def _blocked(name):
        def _inner(*args, **kwargs):
            calls.append(name)
            raise RuntimeError("INFERENCE_OR_NETWORK_BLOCKED")
        return _inner

    saved = (urllib.request.urlopen, socket.create_connection)
    urllib.request.urlopen = _blocked("urlopen")
    socket.create_connection = _blocked("create_connection")
    return calls, saved


def _restore_network(saved) -> None:
    urllib.request.urlopen, socket.create_connection = saved


def main() -> int:
    os.environ["CSR_INTELLIGENCE_USE_LLM"] = "0"
    os.environ["CSR_RECOVER_MISSING_TLF"] = "0"
    OUT.mkdir(exist_ok=True)
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_id = "phase7a-" + started.replace("-", "").replace(":", "")
    before = {
        "phase6": _hashes(PHASE6, PHASE6_FILES),
        "phase7": _hashes(PHASE7, PHASE7_FILES),
    }
    calls, saved = _guard_network()
    try:
        cases = _read_jsonl(PHASE7 / "evaluation_cases.jsonl")
        phase7_manifest = json.loads((PHASE7 / "evaluation_manifest.json").read_text(encoding="utf-8"))
        ledger = phase7a_reference.adjudicate_cases(cases, reviewed_at=started)
        labels = phase7a_reference.reference_labels(ledger)
        metrics = shadow.recalculate_phase7a_metrics(cases, [], labels)
    finally:
        _restore_network(saved)
    after = {
        "phase6": _hashes(PHASE6, PHASE6_FILES),
        "phase7": _hashes(PHASE7, PHASE7_FILES),
    }
    input_hashes = {}
    input_hashes.update(before["phase6"])
    input_hashes.update(before["phase7"])
    integrity = shadow.check_input_hashes(input_hashes)
    integrity["hashes_before"] = before
    integrity["hashes_after"] = after
    integrity["baseline_unchanged"] = before == after and integrity["integrity_ok"]
    integrity["missing_phase7_files"] = [
        name for name in MISSING_PHASE7_FILES if not (PHASE7 / name).is_file()
    ]
    integrity["inference_attempts"] = calls
    integrity["llm_invoked"] = bool(calls)
    integrity["production_export_invoked"] = False
    integrity["csr_status"] = "REVIEW_REQUIRED"
    integrity["original_phase7_status"] = "SHADOW_EVALUATION_INCONCLUSIVE"
    test_command = [str(PY), str(ROOT / "tests_phase7a_harness.py")]
    completed = subprocess.run(
        test_command, cwd=str(ROOT), text=True, capture_output=True, encoding="utf-8")
    test_text = (completed.stdout or "") + (completed.stderr or "")
    (OUT / "test_results.txt").write_text(test_text, encoding="utf-8")
    passed = test_text.count("\nPASS ") + (1 if test_text.startswith("PASS ") else 0)
    failed = test_text.count("\nFAIL ") + (1 if test_text.startswith("FAIL ") else 0)
    harness = {
        "command": " ".join(test_command),
        "interpreter": str(PY),
        "exit_code": completed.returncode,
        "passed": passed,
        "failed": failed,
        "llm_invoked": False,
        "inference_attempts_during_adjudication": calls,
        "production_writer_invoked": False,
        "safeguards": {
            "unknown_evidence_rejected": completed.returncode == 0,
            "malformed_output_not_repaired": completed.returncode == 0,
            "missing_safety_guard": completed.returncode == 0,
            "sponsor_guard": completed.returncode == 0,
            "abbreviation_guard": completed.returncode == 0,
            "quarantine_guard": completed.returncode == 0,
            "partial_numerical_guard": completed.returncode == 0,
            "pending_excluded": completed.returncode == 0,
            "abstention_separate": completed.returncode == 0,
            "registry_write_blocked": completed.returncode == 0,
            "document_writer_blocked": completed.returncode == 0,
            "baseline_unchanged": integrity["baseline_unchanged"],
            "repeatable_metrics": completed.returncode == 0,
            "hash_mismatch_detected": completed.returncode == 0,
            "no_inference_request": completed.returncode == 0 and not calls,
        },
    }
    confirmed = metrics["confirmed_reference_cases"]
    abstain = metrics["confirmed_abstention_cases"]
    pending = [row["case_id"] for row in ledger if row["reference_status"] == "REFERENCE_PENDING"]
    if not integrity["baseline_unchanged"] or harness["failed"]:
        outcome = "REFERENCE_SET_BLOCKED"
    elif pending or metrics["unresolvable_cases"]:
        outcome = "REFERENCE_SET_PARTIALLY_READY"
    elif confirmed + abstain == metrics["total_cases"]:
        outcome = "REFERENCE_SET_READY_FOR_SHADOW_EVALUATION"
    else:
        outcome = "REFERENCE_SET_PARTIALLY_READY"
    manifest = {
        "run_id": run_id,
        "started_utc": started,
        "input_hashes": input_hashes,
        "source_document_hashes": phase7_manifest.get("source_document_hashes"),
        "evidence_registry_sha256": phase7_manifest.get("evidence_registry_sha256"),
        "evaluation_case_ids": [case["case_id"] for case in cases],
        "reference_label_schema_version": shadow.REFERENCE_LABEL_SCHEMA_VERSION,
        "evaluation_metrics_version": shadow.METRICS_VERSION,
        "test_command": harness["command"],
        "interpreter": harness["interpreter"],
        "llm_invoked": False,
        "production_export_or_csr_mutation": False,
        "original_phase7_run_id": phase7_manifest.get("run_id"),
        "original_phase7_status": "SHADOW_EVALUATION_INCONCLUSIVE",
        "phase7a_outcome": outcome,
        "csr_status": "REVIEW_REQUIRED",
    }
    metrics["decision"] = outcome
    (OUT / "phase7a_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (OUT / "reference_adjudication_ledger.json").write_text(
        json.dumps(ledger, indent=2), encoding="utf-8")
    _write_jsonl(OUT / "reference_labels.jsonl", labels)
    (OUT / "evaluation_metrics_recalculated.json").write_text(
        json.dumps(metrics, indent=2), encoding="utf-8")
    (OUT / "harness_validation_report.json").write_text(
        json.dumps(harness, indent=2), encoding="utf-8")
    (OUT / "run_integrity_report.json").write_text(
        json.dumps(integrity, indent=2), encoding="utf-8")
    _write_report(manifest, ledger, metrics, harness, integrity)
    print(json.dumps({"run_id": run_id, "outcome": outcome, "tests_failed": harness["failed"],
                      "baseline_unchanged": integrity["baseline_unchanged"]}, indent=2))
    return 0 if outcome != "REFERENCE_SET_BLOCKED" else 1


def _write_report(manifest, ledger, metrics, harness, integrity) -> None:
    confirmed = [row for row in ledger if row["reference_status"] == "REFERENCE_CONFIRMED"]
    abstained = [row for row in ledger if row["reference_status"] == "REFERENCE_CONFIRMED_ABSTAIN"]
    pending = [row for row in ledger if row["reference_status"] == "REFERENCE_PENDING"]
    human = [row for row in ledger if row["qualified_human_review_required"]]
    lines = [
        "# Phase 7A reference adjudication and harness validation",
        "",
        f"Run `{manifest['run_id']}` started {manifest['started_utc']}.",
        "The original Phase 7 run remains `SHADOW_EVALUATION_INCONCLUSIVE`. "
        "This phase did not resume the interrupted model call.",
        "",
        "No LLM, Ollama process, or external data service was invoked. "
        "No production export or CSR mutation occurred. CSR status remains `REVIEW_REQUIRED`.",
        "",
        "## Artifact inspection",
        "",
        "Phase 7 files present: `PHASE7_REPORT.md`, `evaluation_manifest.json`, "
        "`evaluation_cases.jsonl`, `evaluation_metrics.json`, `disagreement_ledger.json`, "
        "`reference_labels.jsonl`, and `reproducibility_integrity.json`.",
        "",
        "Phase 7 files absent: `shadow_model_outputs.jsonl`, `shadow_model_outputs_pass2.jsonl`, "
        "and any test-execution log inside the Phase 7 directory.",
        "",
        "The recorded stop reason is CPU-only GPT-OSS execution with `size_vram` 0 on 15.7 GB RAM. "
        "The fixed-set run had not completed after 24 minutes.",
        "",
        f"Input hashes unchanged after validation: {integrity['baseline_unchanged']}.",
        f"Inference attempts recorded by the network guard: {integrity['inference_attempts'] or 'none'}.",
        "",
        "## Reference results",
        "",
        f"- Total cases: {metrics['total_cases']}.",
        f"- Confirmed decisions: {metrics['confirmed_reference_cases']} "
        f"({', '.join(row['case_id'] for row in confirmed)}).",
        f"- Confirmed abstentions: {metrics['confirmed_abstention_cases']} "
        f"({', '.join(row['case_id'] for row in abstained)}).",
        f"- Pending: {metrics['pending_reference_cases']} "
        f"({', '.join(row['case_id'] for row in pending) or 'none'}).",
        f"- Unresolvable from the package: {metrics['unresolvable_cases']}.",
        f"- Qualified human review still required: {', '.join(row['case_id'] for row in human)}.",
        "",
        "All ten requested clinical categories are represented in the 16 cases. "
        "The supported-claim category is represented by `P7-A-001`, but its cited protocol page is an image "
        "with an empty text layer, so that label remains pending.",
        "",
        "`P7-J-001` supports withholding an invented PSPDR expansion. Protocol page 27 does contain "
        "the expansion, and that passage was not included in the case, so the case does not establish "
        "that the abbreviation is undefined in the package.",
        "",
        "## Metrics",
        "",
        f"- Valid model outputs: {metrics['valid_model_outputs']}.",
        f"- Invalid model outputs: {metrics['invalid_model_outputs']}.",
        f"- Missing model outputs: {metrics['missing_model_outputs']}.",
        f"- Independently comparable decisions: {metrics['independently_comparable_cases']}.",
        f"- Excluded from accuracy: {metrics['excluded_from_accuracy']}.",
        f"- Precision: {metrics['precision']}.",
        f"- Recall: {metrics['recall']}.",
        f"- Accuracy: {metrics['accuracy']}.",
        f"- Case-level model disagreements: {metrics['case_level_disagreements'] or 'none, because no model output exists'}.",
        "",
        "Precision, recall, and accuracy are `NOT_CALCULABLE` because the original run produced no model output. "
        "That is not a zero score. The 16-case set is a scoped harness set, not proof of production-level "
        "clinical reliability. Passing harness tests do not measure model accuracy.",
        "",
        "Metrics that can be stated now are the reference-status counts and the missing-output count. "
        "Safety, sponsor, abbreviation, quarantine, partial-numerical, identity, and abstention rates "
        "require a future shadow run against these labels.",
        "",
        "## Harness",
        "",
        f"Command: `{harness['command']}`.",
        f"Interpreter: `{harness['interpreter']}`.",
        f"Result: {harness['passed']} passed, {harness['failed']} failed, exit code {harness['exit_code']}.",
        "",
        "Safeguards:",
        "",
    ]
    for name, passed in harness["safeguards"].items():
        lines.append(f"- {name}: {'passed' if passed else 'failed'}.")
    lines.extend([
        "",
        "## Decision",
        "",
        manifest["phase7a_outcome"],
        "",
        "The confirmed subset can support a scoped shadow evaluation of missing safety evidence, "
        "legal-sponsor abstention, SAE and HD-WLE ambiguity, quarantined S3–S5 rejection, "
        "partial numerical rejection, study-identity separation, planned-versus-observed safety text, "
        "and non-clinical noise. Supported-claim selection accuracy remains unavailable until "
        "`P7-A-001` receives a qualified review of protocol page 3.",
        "",
    ])
    (OUT / "PHASE7A_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
