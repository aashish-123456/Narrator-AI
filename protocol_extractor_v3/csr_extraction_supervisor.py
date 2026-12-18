"""Supervised extraction jobs.

This layer starts, cancels, and records extraction work. It does not modify
extract_pdf or pip_bridge.py. A client timeout is recorded as a deadline or
cancellation; it is not treated as proof that a model process has stopped.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
import uuid
from pathlib import Path

STATES = (
    "QUEUED",
    "RUNNING",
    "PARTIALLY_EXTRACTED",
    "EXTRACTION_FAILED",
    "CANCELLED",
    "COMPLETED",
    "VALIDATION_FAILED",
)
TERMINAL = {"PARTIALLY_EXTRACTED", "EXTRACTION_FAILED", "CANCELLED", "COMPLETED", "VALIDATION_FAILED"}
ACTIVE = {"QUEUED", "RUNNING"}
DEFAULT_ROOT = Path(__file__).resolve().parent / "extraction_jobs"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    if os.name == "nt":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(int(pid), 0)
    except OSError:
        return False
    return True


def _terminate(pid: int, *, force: bool) -> None:
    if os.name == "nt":
        args = ["taskkill", "/PID", str(pid), "/T"]
        if force:
            args.append("/F")
        subprocess.run(args, capture_output=True, text=True)
        return
    try:
        os.kill(int(pid), 9 if force else 15)
    except OSError:
        return


def coverage_explanation(*, pipeline_status: str, coverage_pct: float, intermediate_text_regions: int, coverage_validator_ran: bool) -> dict:
    """Zero coverage with saved text regions is an incomplete stage, not a finished document."""
    complete = pipeline_status in {"complete", "needs_review"} and coverage_validator_ran and coverage_pct > 0
    if pipeline_status == "processing" and coverage_pct == 0 and intermediate_text_regions:
        reason = (
            "CoverageValidator has not run. The stored text regions are an intermediate stage "
            "and are not page coverage."
        )
    elif coverage_pct == 0:
        reason = "No coverage has been committed for this document."
    else:
        reason = "Coverage was written by the extraction pipeline."
    return {
        "displayed_coverage": coverage_pct,
        "complete": complete,
        "intermediate_text_regions": intermediate_text_regions,
        "reason": reason,
    }


class JobStore:
    def __init__(self, root: Path | None = None):
        self.root = Path(root or DEFAULT_ROOT)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "jobs.json"
        self.logs = self.root / "logs"
        self.logs.mkdir(parents=True, exist_ok=True)

    def _read(self) -> list[dict]:
        if not self.path.exists():
            return []
        return json.loads(self.path.read_text(encoding="utf-8")).get("jobs") or []

    def _write(self, jobs: list[dict]) -> None:
        payload = json.dumps({"jobs": jobs}, indent=2)
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_text(payload, encoding="utf-8")
        temporary.replace(self.path)

    def list_jobs(self) -> list[dict]:
        return self._read()

    def get(self, job_id: str) -> dict | None:
        return next((job for job in self._read() if job["job_id"] == job_id), None)

    def _save_job(self, job: dict) -> dict:
        jobs = [item for item in self._read() if item["job_id"] != job["job_id"]]
        jobs.append(job)
        self._write(jobs)
        return job

    def reconcile(self, *, now: float | None = None) -> "JobStore":
        moment = time.time() if now is None else now
        for job in self._read():
            if job["state"] != "RUNNING":
                continue
            started = float(job.get("started_epoch") or moment)
            if moment - started > float(job["deadline_seconds"]):
                self._stop(job, "job_deadline", "EXTRACTION_FAILED")
                continue
            if job.get("pid") and not _alive(job.get("pid")):
                result = self._result(job["job_id"])
                if result:
                    self._apply_result(job, result)
                else:
                    job["state"] = "EXTRACTION_FAILED"
                    job["failure_class"] = "worker_crash"
                    job["finished_at"] = _now()
                    job["library_visible_as_complete"] = False
                    self._save_job(job)
        return self

    def submit(
        self,
        source: Path,
        command: list[str],
        *,
        deadline_seconds: int = 120,
        request_timeout_seconds: int = 600,
        force: bool = False,
    ) -> dict:
        self.reconcile()
        source = Path(source)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if not force:
            for job in self._read():
                if job["source_sha256"] == digest and job["state"] in ACTIVE | {"COMPLETED"}:
                    return job
        job_id = uuid.uuid4().hex
        stdout = self.logs / f"{job_id}.stdout"
        stderr = self.logs / f"{job_id}.stderr"
        job = {
            "job_id": job_id,
            "source_sha256": digest,
            "source_name": source.name,
            "source_path": str(source),
            "state": "QUEUED",
            "pid": None,
            "parent_pid": os.getpid(),
            "created_at": _now(),
            "started_at": None,
            "started_epoch": None,
            "finished_at": None,
            "deadline_seconds": int(deadline_seconds),
            "request_timeout_seconds": int(request_timeout_seconds),
            "failure_class": None,
            "exit_code": None,
            "stdout_path": str(stdout),
            "stderr_path": str(stderr),
            "coverage_pct": None,
            "intermediate_text_regions": 0,
            "coverage_validator_ran": False,
            "library_visible_as_complete": False,
            "detail": "",
            "command": command,
        }
        env = os.environ.copy()
        env["CSR_JOB_ID"] = job_id
        env["CSR_JOB_RESULT"] = str(self.root / "results" / f"{job_id}.json")
        env["CSR_SOURCE_SHA256"] = digest
        env["CSR_SOURCE_PATH"] = str(source)
        env["CSR_LLM_ROUTING"] = "local"
        env.pop("OLLAMA_API_KEY", None)
        Path(env["CSR_JOB_RESULT"]).parent.mkdir(parents=True, exist_ok=True)
        out_handle = stdout.open("w", encoding="utf-8")
        err_handle = stderr.open("w", encoding="utf-8")
        process = subprocess.Popen(command, env=env, stdout=out_handle, stderr=err_handle)
        out_handle.close()
        err_handle.close()
        job["pid"] = process.pid
        job["state"] = "RUNNING"
        job["started_at"] = _now()
        job["started_epoch"] = time.time()
        return self._save_job(job)

    def cancel(self, job_id: str, *, cleanup_seconds: float = 2.0) -> dict:
        job = self.get(job_id)
        if job is None:
            raise KeyError(job_id)
        if job["state"] in TERMINAL:
            return job
        return self._stop(job, "user_cancellation", "CANCELLED", cleanup_seconds=cleanup_seconds)

    def _stop(self, job: dict, failure_class: str, state: str, *, cleanup_seconds: float = 2.0) -> dict:
        pid = job.get("pid")
        if pid and _alive(pid):
            _terminate(int(pid), force=False)
            deadline = time.time() + cleanup_seconds
            while time.time() < deadline and _alive(pid):
                time.sleep(0.1)
            if _alive(pid):
                _terminate(int(pid), force=True)
                deadline = time.time() + cleanup_seconds
                while time.time() < deadline and _alive(pid):
                    time.sleep(0.1)
        job["state"] = state
        job["failure_class"] = failure_class
        job["finished_at"] = _now()
        job["worker_alive_after_stop"] = bool(pid and _alive(pid))
        job["library_visible_as_complete"] = False
        if failure_class == "job_deadline":
            job["detail"] = "The supervised job deadline cancelled the worker. The model process may still be running inside Ollama."
        elif failure_class == "user_cancellation":
            job["detail"] = "The operator cancelled the job. A client timeout is not proof that the model process stopped."
        return self._save_job(job)

    def _result(self, job_id: str) -> dict | None:
        path = self.root / "results" / f"{job_id}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def _apply_result(self, job: dict, result: dict) -> dict:
        state = result.get("state") or "EXTRACTION_FAILED"
        if state not in STATES:
            state = "EXTRACTION_FAILED"
        if state == "COMPLETED" and not result.get("validation_passed"):
            state = "VALIDATION_FAILED"
        job["state"] = state
        job["failure_class"] = result.get("failure_class")
        job["exit_code"] = result.get("exit_code")
        job["coverage_pct"] = result.get("coverage_pct")
        job["intermediate_text_regions"] = int(result.get("intermediate_text_regions") or 0)
        job["coverage_validator_ran"] = bool(result.get("coverage_validator_ran"))
        job["finished_at"] = _now()
        job["library_visible_as_complete"] = state == "COMPLETED"
        job["detail"] = result.get("detail") or ""
        return self._save_job(job)

    def poll(self, job_id: str) -> dict:
        self.reconcile()
        job = self.get(job_id)
        if job is None:
            raise KeyError(job_id)
        if job["state"] == "RUNNING" and job.get("pid") and not _alive(job.get("pid")):
            result = self._result(job_id)
            if result:
                return self._apply_result(job, result)
            job["state"] = "EXTRACTION_FAILED"
            job["failure_class"] = "worker_crash"
            job["finished_at"] = _now()
            job["library_visible_as_complete"] = False
            return self._save_job(job)
        return job


def library_row(job: dict) -> dict:
    explanation = coverage_explanation(
        pipeline_status="processing" if job["state"] != "COMPLETED" else "complete",
        coverage_pct=float(job.get("coverage_pct") or 0),
        intermediate_text_regions=int(job.get("intermediate_text_regions") or 0),
        coverage_validator_ran=bool(job.get("coverage_validator_ran")),
    )
    return {
        "filename": job.get("source_name"),
        "source_sha256": job.get("source_sha256"),
        "state": job.get("state"),
        "shown_as_complete": job.get("state") == "COMPLETED" and job.get("library_visible_as_complete") is True,
        "failure_class": job.get("failure_class") or "",
        "detail": job.get("detail") or explanation["reason"],
        "coverage_pct": explanation["displayed_coverage"],
        "coverage_reason": explanation["reason"],
    }


def contain_partial(*, root: Path, source_name: str, source_sha256: str, intermediate_text_regions: int, detail: str) -> dict:
    """Record an already-stopped partial extract. This does not promote it to completed."""
    store = JobStore(root)
    job = {
        "job_id": uuid.uuid4().hex,
        "source_sha256": source_sha256,
        "source_name": source_name,
        "source_path": "",
        "state": "PARTIALLY_EXTRACTED",
        "pid": None,
        "parent_pid": None,
        "created_at": _now(),
        "started_at": None,
        "started_epoch": None,
        "finished_at": _now(),
        "deadline_seconds": 600,
        "request_timeout_seconds": 600,
        "failure_class": "request_timeout",
        "exit_code": None,
        "stdout_path": "",
        "stderr_path": "",
        "coverage_pct": 0,
        "intermediate_text_regions": intermediate_text_regions,
        "coverage_validator_ran": False,
        "library_visible_as_complete": False,
        "detail": detail,
        "command": [],
        "worker_alive_after_stop": False,
    }
    return store._save_job(job)
