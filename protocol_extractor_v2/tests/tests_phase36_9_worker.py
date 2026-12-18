"""Supervised extraction lifecycle. Does not call extract_pdf or a model."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import csr_extraction_supervisor as supervisor
import csr_package_readiness as readiness
import study_package_gate as gate
import tests_regression as regression

ROOT = Path(__file__).resolve().parent
ELCA_DB = ROOT / "oncology_phase36_6_acceptance" / "pipeline_library" / "pip.sqlite"


def _worker(tmp: Path, body: str) -> Path:
    path = tmp / "worker.py"
    path.write_text(body, encoding="utf-8")
    return path


def test_cancel_stops_the_child_and_grandchild():
    tmp = ROOT / "oncology_phase36_9_acceptance" / "_tmp_cancel"
    if tmp.exists():
        for child in tmp.rglob("*"):
            if child.is_file():
                child.unlink()
    tmp.mkdir(parents=True, exist_ok=True)
    pid_file = tmp / "grandchild.txt"
    script = _worker(tmp, (
        "import os, subprocess, sys, time\n"
        "from pathlib import Path\n"
        "grandchild = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"Path(r'{pid_file}').write_text(str(grandchild.pid), encoding='utf-8')\n"
        "time.sleep(60)\n"
    ))
    source = tmp / "source.bin"
    source.write_bytes(b"synthetic-source")
    store = supervisor.JobStore(tmp / "jobs")
    job = store.submit(source, [sys.executable, str(script)], deadline_seconds=30)
    for _ in range(50):
        if pid_file.exists():
            break
        time.sleep(0.1)
    grandchild = int(pid_file.read_text(encoding="utf-8"))
    stopped = store.cancel(job["job_id"], cleanup_seconds=3)
    assert stopped["state"] == "CANCELLED"
    assert stopped["failure_class"] == "user_cancellation"
    assert stopped["worker_alive_after_stop"] is False
    assert supervisor._alive(grandchild) is False
    assert stopped["library_visible_as_complete"] is False
    print("PASS test_cancel_stops_the_child_and_grandchild")


def test_duplicate_submit_does_not_start_a_second_worker():
    tmp = ROOT / "oncology_phase36_9_acceptance" / "_tmp_duplicate"
    tmp.mkdir(parents=True, exist_ok=True)
    script = _worker(tmp, "import time\ntime.sleep(30)\n")
    source = tmp / "source.bin"
    source.write_bytes(b"same-bytes")
    store = supervisor.JobStore(tmp / "jobs")
    first = store.submit(source, [sys.executable, str(script)], deadline_seconds=30)
    second = store.submit(source, [sys.executable, str(script)], deadline_seconds=30)
    assert first["job_id"] == second["job_id"]
    assert len([job for job in store.list_jobs() if job["state"] == "RUNNING"]) == 1
    store.cancel(first["job_id"], cleanup_seconds=3)
    print("PASS test_duplicate_submit_does_not_start_a_second_worker")


def test_deadline_and_crash_are_distinct():
    tmp = ROOT / "oncology_phase36_9_acceptance" / "_tmp_deadline"
    tmp.mkdir(parents=True, exist_ok=True)
    script = _worker(tmp, "import time\ntime.sleep(30)\n")
    source = tmp / "source.bin"
    source.write_bytes(b"deadline-source")
    store = supervisor.JobStore(tmp / "jobs")
    job = store.submit(source, [sys.executable, str(script)], deadline_seconds=1)
    time.sleep(1.2)
    reconciled = store.reconcile().get(job["job_id"])
    assert reconciled["state"] == "EXTRACTION_FAILED"
    assert reconciled["failure_class"] == "job_deadline"
    assert reconciled["worker_alive_after_stop"] is False
    crashed = {
        "job_id": "dead-job",
        "source_sha256": "abc",
        "source_name": "gone.pdf",
        "state": "RUNNING",
        "pid": 999999,
        "started_epoch": time.time(),
        "deadline_seconds": 600,
        "coverage_pct": 0,
        "intermediate_text_regions": 0,
        "coverage_validator_ran": False,
        "library_visible_as_complete": False,
        "failure_class": None,
        "detail": "",
    }
    (tmp / "jobs" / "jobs.json").write_text(json.dumps({"jobs": store.list_jobs() + [crashed]}), encoding="utf-8")
    found = supervisor.JobStore(tmp / "jobs").reconcile().get("dead-job")
    assert found["failure_class"] == "worker_crash"
    assert found["state"] == "EXTRACTION_FAILED"
    print("PASS test_deadline_and_crash_are_distinct")


def test_completed_result_requires_validation_and_partial_stays_incomplete():
    tmp = ROOT / "oncology_phase36_9_acceptance" / "_tmp_result"
    tmp.mkdir(parents=True, exist_ok=True)
    store = supervisor.JobStore(tmp / "jobs")
    source = tmp / "source.bin"
    source.write_bytes(b"result-source")
    script = _worker(tmp, (
        "import json, os\n"
        "from pathlib import Path\n"
        "Path(os.environ['CSR_JOB_RESULT']).write_text(json.dumps({\n"
        "  'state': 'COMPLETED', 'validation_passed': False, 'coverage_pct': 0,\n"
        "  'coverage_validator_ran': False, 'exit_code': 0}), encoding='utf-8')\n"
    ))
    job = store.submit(source, [sys.executable, str(script)], deadline_seconds=20)
    for _ in range(40):
        current = store.poll(job["job_id"])
        if current["state"] != "RUNNING":
            break
        time.sleep(0.1)
    assert current["state"] == "VALIDATION_FAILED"
    assert current["library_visible_as_complete"] is False
    contained = supervisor.contain_partial(
        root=tmp / "elca-jobs",
        source_name="coronary artery disease.pdf",
        source_sha256="b0f35fe25a1b70d477d4e9c6c79eb99adc3f76d7976d2c5eccbfb3dd590a959e",
        intermediate_text_regions=1196,
        detail="Page 3 vision request timed out. The pipeline row remains processing.",
    )
    row = supervisor.library_row(contained)
    assert row["state"] == "PARTIALLY_EXTRACTED"
    assert row["shown_as_complete"] is False
    assert "intermediate" in row["coverage_reason"].lower()
    if ELCA_DB.exists():
        import sqlite3
        status, coverage = sqlite3.connect(f"file:{ELCA_DB.as_posix()}?mode=ro", uri=True).execute(
            "select status, coverage_pct from documents where filename=?",
            ("coronary artery disease.pdf",),
        ).fetchone()
        assert status == "processing" and coverage == 0
    print("PASS test_completed_result_requires_validation_and_partial_stays_incomplete")


def test_real_package_dependencies_and_synthetic_match():
    os.environ.pop("CSR_ENFORCE_STUDY_PACKAGE", None)
    protocol = regression._doc("protocol", "coronary artery disease.pdf", regression._PROTO_ELCA)
    foreign_tlf = regression._doc("tlf", "Tables and figures.pdf", regression._TLF_FOREIGN)
    foreign_sap = regression._doc("sap", "SAP_002(Common Warts).pdf", regression._SAP_FOREIGN)
    mixed = gate.assess_package([protocol, foreign_sap, foreign_tlf], required_types=("sap", "tlf"))
    report = readiness.dependency_report(mixed)
    assert report["verified_protocol"] is True
    assert report["matched_sap"] is False
    assert report["matched_tlf"] is False
    assert report["can_generate"] is False
    assert report["enforcement_mode"] == "ADVISORY"
    assert report["accepted_for_population"] is False
    synthetic = "SYN-P369-8801"
    proto = (
        f"SYNTHETIC FIXTURE — not a clinical study\nProtocol Number: {synthetic}\n"
        "Sponsor: Synthetic Sponsor\nInvestigational Product: Synthetic Device\n"
        "Indication: Synthetic Condition\nA study of the synthetic device."
    )
    sap = f"Statistical Analysis Plan\nProtocol Number: {synthetic}\nAnalysis of the synthetic endpoint."
    tlf = f"Table 14.1 Synthetic counts\nStudy {synthetic}\nArm A 1/10 (10.0%). SYNTHETIC FIXTURE."
    valid = gate.assess_package([
        regression._doc("protocol", "synthetic_protocol.pdf", proto),
        regression._doc("sap", "synthetic_sap.pdf", sap),
        regression._doc("tlf", "synthetic_tlf.pdf", tlf),
    ], required_types=("sap", "tlf"))
    ready = readiness.dependency_report(valid)
    assert ready["canonical_study_id"] == synthetic
    assert ready["verified_protocol"] and ready["matched_sap"] and ready["matched_tlf"]
    assert ready["can_generate"] is True
    assert ready["unresolved_conflicts"] == []
    assert readiness.supported_objectives(
        [protocol, foreign_sap, foreign_tlf], mixed,
    ) is None
    quoted = readiness.supported_objectives([
        regression._doc("protocol", "synthetic_protocol.pdf", proto),
        regression._doc("sap", "synthetic_sap.pdf", sap),
        regression._doc("tlf", "synthetic_tlf.pdf", tlf),
    ], valid)
    assert quoted is not None and synthetic in quoted.markdown
    assert "Draft, not approved." in quoted.markdown
    assert "1/10 (10.0%)" in quoted.markdown
    print("PASS test_real_package_dependencies_and_synthetic_match")


def _main() -> None:
    tests = [
        test_cancel_stops_the_child_and_grandchild,
        test_duplicate_submit_does_not_start_a_second_worker,
        test_deadline_and_crash_are_distinct,
        test_completed_result_requires_validation_and_partial_stays_incomplete,
        test_real_package_dependencies_and_synthetic_match,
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
