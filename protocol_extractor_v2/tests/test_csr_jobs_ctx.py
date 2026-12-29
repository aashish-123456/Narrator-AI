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
