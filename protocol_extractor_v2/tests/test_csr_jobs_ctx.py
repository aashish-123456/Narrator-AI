"""User report 2026-12-29: 'CSR Word export failed ... StopException'. Since Streamlit 1.69 a
worker thread that carries the page's ScriptRunContext is cancelled (StopException at its next
st.session_state access) when the page reruns — Build CSR calls st.rerun() right after starting the
job. The background job must keep the session but not the page run's stop signal."""
import threading
import time
from dataclasses import dataclass

import csr_ui_jobs


class _Coord:
    def should_stop(self):
        return True


@dataclass
class _Ctx:
    session_state: dict
    parallel_coordinator: object = None


def test_job_ctx_drops_parallel_stop_signal(monkeypatch):
    page_ctx = _Ctx(session_state={"pip_result": "pr"}, parallel_coordinator=_Coord())
    attached = {}

    monkeypatch.setattr(csr_ui_jobs, "get_script_run_ctx", lambda: page_ctx)
    monkeypatch.setattr(csr_ui_jobs, "add_script_run_ctx",
                        lambda th, ctx: attached.setdefault("ctx", ctx))
    jid = csr_ui_jobs.start_job("t", lambda log, prog: "ok")
    job = csr_ui_jobs.poll_job(jid)
    job.future.result(timeout=10)

    assert job.status == "done", job.error
    assert attached["ctx"].parallel_coordinator is None          # no inherited stop signal
    assert attached["ctx"].session_state is page_ctx.session_state  # same session
    assert page_ctx.parallel_coordinator is not None              # page's own ctx untouched


def test_reconnected_session_reattaches_own_running_job(monkeypatch):
    """User report 2026-12-29: after the browser reconnected (laptop lock / network blip) the
    Composer showed no progress — the new session no longer knew the running job's id."""
    monkeypatch.setattr(csr_ui_jobs, "get_script_run_ctx", lambda: None)
    gate = threading.Event()
    jid = csr_ui_jobs.start_job("CSR Word export", lambda log, prog: gate.wait(5), owner="user-a")
    try:
        fresh = {}
        assert csr_ui_jobs.reattach(fresh, "csr_export_job_id", "CSR Word export", "user-a") == jid
        assert fresh["csr_export_job_id"] == jid
        other = {}
        assert csr_ui_jobs.reattach(other, "csr_export_job_id", "CSR Word export", "user-b") is None
        assert "csr_export_job_id" not in other                 # never another user's job
        own = {"csr_export_job_id": "keep"}
        assert csr_ui_jobs.reattach(own, "csr_export_job_id", "CSR Word export", "user-a") == "keep"
    finally:
        gate.set()
        csr_ui_jobs.poll_job(jid).future.result(timeout=10)
        csr_ui_jobs.clear_job(jid)


def test_consumed_job_is_not_reattached(monkeypatch):
    monkeypatch.setattr(csr_ui_jobs, "get_script_run_ctx", lambda: None)
    jid = csr_ui_jobs.start_job("CSR content", lambda log, prog: "ok", owner="user-a")
    csr_ui_jobs.poll_job(jid).future.result(timeout=10)
    csr_ui_jobs.clear_job(jid)                                  # result already applied by a page
    assert csr_ui_jobs.reattach({}, "csr_content_job_id", "CSR content", "user-a") is None
