"""Background CSR build jobs (survive Streamlit tab / nav reruns).

Runs heavy work in a module-level thread pool so switching sidebar tabs does not
cancel an in-flight vision pass or Word export.

`_POOL` stays **max_workers=1** so only one Word COM apartment runs at a time.
Multi-document PDF extraction parallelism lives in `pdf_extractor_ui` (CSR_TABLE_WORKERS).
Pre-Word HTML/TLF prefetch runs in `csr_export.warm_export_caches_before_word` before COM opens.
"""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable
from csr_exc import swallow

try:
    from streamlit.runtime.scriptrunner import add_script_run_ctx, get_script_run_ctx
except Exception:  # noqa: BLE001
    add_script_run_ctx = None  # type: ignore
    get_script_run_ctx = None  # type: ignore

_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="csr_build")
_JOBS: dict[str, "CsrBuildJob"] = {}


@dataclass
class CsrBuildJob:
    job_id: str
    label: str
    future: Future
    status: str = "running"
    error: str = ""
    result: Any = None
    log: list[str] = field(default_factory=list)
    progress_frac: float = 0.0
    phase: str = "Starting…"
    started_at: float = field(default_factory=time.time)
    owner: str = ""   # signed-in username that started the job (reattach after a reconnect)

    def append(self, msg: str) -> None:
        self.log.append(msg)
        if msg:
            self.phase = msg

    def set_progress(self, frac: float, msg: str = "") -> None:
        self.progress_frac = max(0.0, min(1.0, float(frac)))
        if msg:
            self.append(msg)


def start_job(
    label: str,
    fn: Callable[[Callable[[str], None], Callable[[float, str], None]], Any],
    owner: str = "",
) -> str:
    """Run ``fn(log, set_progress)`` in the background; returns job_id."""
    job_id = uuid.uuid4().hex[:12]
    job = CsrBuildJob(job_id=job_id, label=label, future=None, owner=owner)  # type: ignore

    def _log(msg: str) -> None:
        job.append(msg)

    def _progress(frac: float, msg: str = "") -> None:
        job.set_progress(frac, msg)

    ctx = get_script_run_ctx() if get_script_run_ctx else None
    if ctx is not None and getattr(ctx, "parallel_coordinator", None) is not None:
        # Streamlit >= 1.69: a thread carrying the page run's parallel coordinator is cancelled
        # (StopException at its next st.session_state access) as soon as the page reruns — and
        # Build CSR reruns right after starting the job. Give the job a copy of the context with
        # the same session but without that page-run stop signal (user report 2026-12-29).
        import copy as _copy
        ctx = _copy.copy(ctx)
        ctx.parallel_coordinator = None

    def _run():
        # Attach the Streamlit session to this worker so st.session_state writes work
        # and "missing ScriptRunContext" is not logged on every access.
        if ctx is not None and add_script_run_ctx is not None:
            try:
                add_script_run_ctx(threading.current_thread(), ctx)
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_ui_jobs")
        try:
            job.set_progress(0.01, f"{label} — started")
            job.result = fn(_log, _progress)
            job.set_progress(1.0, f"{label} — finished")
            job.status = "done"
        except Exception as e:
            job.status = "error"
            job.error = f"{type(e).__name__}: {e}\n{traceback.format_exc()}"

    job.future = _POOL.submit(_run)
    _JOBS[job_id] = job
    return job_id


def _running_jobs(content_job_id: str | None, export_job_id: str | None) -> list["CsrBuildJob"]:
    out: list[CsrBuildJob] = []
    for jid in (content_job_id, export_job_id):
        if not jid:
            continue
        j = poll_job(jid)
        if j is not None and j.status == "running":
            out.append(j)
    return out


def render_csr_live_header(
    content_job_id: str | None,
    export_job_id: str | None,
    *,
    log_tail: int = 120,
) -> bool:
    """Prominent live console at top of CSR Composer (returns True if any job is running)."""
    jobs = _running_jobs(content_job_id, export_job_id)
    if not jobs:
        return False
    import streamlit as st

    st.session_state["_csr_live_console"] = True
    st.markdown("### Live — what the CSR build is writing now")
    for job in jobs:
        render_progress_panel(job, key=f"live_{job.job_id}", hero=True, log_tail=log_tail)
    st.divider()
    return True


# High-level build phases shown in the stage tracker ("which phase is building").
# Order = the real build sequence; the current phase is inferred from job.phase text.
_BUILD_STAGES = [
    ("Protocol", "Reading protocol"),
    ("TLF", "Tables · figures"),
    ("Summaries", "AI summaries"),
    ("Assembling", "Drafting sections"),
    ("Word file", "Export .docx"),
]


def _build_stage_index(phase: str, frac: float) -> int:
    """Map the current phase text to a high-level stage index (latest match wins)."""
    p = (phase or "").lower()
    if any(k in p for k in ("word:", "finaliz", ".docx", "downloads", "saved", "export complete", "signature")):
        return 4
    if any(k in p for k in ("writing:", "assembl", "template", "placing", "drafting", "render")):
        return 3
    if any(k in p for k in ("summary", "narrative", "explain", "caption")):
        return 2
    if any(k in p for k in ("tlf", "collecting", "table", "figure", "listing", "graph")):
        return 1
    if any(k in p for k in ("protocol", "sap", "front", "synops", "intro", "objective", "start")):
        return 0
    return min(4, max(0, int((frac or 0) * 5)))  # fallback: progress-fraction bands


def render_build_stages(job: "CsrBuildJob | None") -> None:
    """Horizontal phase tracker: Protocol ✓ → TLF (now) → … so the user sees which
    phase is building (restores the old staged look)."""
    if job is None or job.status not in ("running", "done"):
        return
    import streamlit as st

    done_all = job.status == "done"
    cur = 4 if done_all else _build_stage_index(job.phase, job.progress_frac)
    cells = []
    for i, (title, sub) in enumerate(_BUILD_STAGES):
        is_done = done_all or i < cur
        is_now = (not done_all) and i == cur
        dot = "#16a34a" if is_done else ("#2563eb" if is_now else "transparent")
        ring = "#16a34a" if is_done else ("#2563eb" if is_now else "#9aa4b2")
        txtc = "#16a34a" if is_done else ("#2563eb" if is_now else "#9aa4b2")
        mark = "✓" if is_done else str(i + 1)
        fg = "#ffffff" if (is_done or is_now) else ring
        pulse = ("box-shadow:0 0 0 4px rgba(37,99,235,.18);" if is_now else "")
        conn = "" if i == 0 else (
            f'<div style="flex:1;height:2px;margin:0 2px 20px;'
            f'background:{"#16a34a" if (done_all or i<=cur) else "#4b5563"};opacity:.55;"></div>'
        )
        cells.append(conn)
        cells.append(
            f'<div style="display:flex;flex-direction:column;align-items:center;min-width:72px;">'
            f'<div style="width:26px;height:26px;border-radius:50%;border:2px solid {ring};'
            f'background:{dot};color:{fg};display:flex;align-items:center;justify-content:center;'
            f'font-size:12px;font-weight:700;{pulse}">{mark}</div>'
            f'<div style="margin-top:6px;font-size:12px;font-weight:700;color:{txtc};'
            f'text-align:center;line-height:1.1;">{title}</div>'
            f'<div style="font-size:10px;color:#9aa4b2;text-align:center;line-height:1.1;">{sub}</div>'
            f'</div>'
        )
    st.markdown(
        '<div style="display:flex;align-items:flex-start;justify-content:space-between;'
        'gap:2px;margin:4px 0 10px;">' + "".join(cells) + '</div>',
        unsafe_allow_html=True,
    )


def render_progress_panel(
    job: "CsrBuildJob | None",
    *,
    key: str = "csr_job",
    hero: bool = False,
    log_tail: int = 80,
) -> None:
    """Live progress block for Streamlit (import streamlit only when rendering)."""
    if job is None or job.status != "running":
        return
    import streamlit as st

    render_build_stages(job)  # staged phase tracker (Protocol ✓ -> TLF -> ...)

    # When the page-level live header is shown, inline panels stay compact (no duplicate log).
    if not hero and st.session_state.get("_csr_live_console"):
        st.progress(
            job.progress_frac or 0.0,
            text=(job.phase or "Working…")[:120],
        )
        st.caption(f"**{job.label}** — see **Live** console at top of this page.")
        return

    elapsed = int(time.time() - job.started_at)
    em, es = elapsed // 60, elapsed % 60
    phase = (job.phase or "Working…").strip()
    if hero:
        st.info(f"**Now writing:** {phase[:220]}")
    else:
        st.markdown(f"**{job.label}** — in progress")
    st.progress(job.progress_frac or 0.0, text=phase[:120])
    st.caption(
        f"Elapsed **{em}m {es:02d}s** · log lines **{len(job.log)}** · "
        f"~{int((job.progress_frac or 0) * 100)}%")
    # The Word/docx assembly is the slow COM stage: the bar sits near 12% and per-section
    # updates are sparse, so it looks frozen. Set expectations UP FRONT (not after 10 min)
    # so the user knows roughly how long to wait and that a near-12% bar is normal.
    if _build_stage_index(job.phase, job.progress_frac) >= 3:
        st.info(
            "📄 **Building the Word document — the slow stage.** Expect about **15–40 minutes** "
            "for a full ~150-page CSR. The bar stays near **12%** while Word assembles the "
            "template over COM — this is **normal, not stuck**. Keep this tab open and stop the "
            "PC from sleeping; the log below lists each section/table as it is placed. The PDF "
            "renders after the .docx is ready.")
    elif elapsed >= 600 and (job.progress_frac or 0) < 0.2:
        st.caption(
            "If % stays near **12%** for many minutes, **Word is still assembling** the template "
            "(normal: 15–40 min). Lines below show each section/table as it is placed.")
    tail = job.log[-log_tail:] if job.log else []
    last = tail[-1] if tail else "(waiting for first step…)"
    if hero and len(tail) > 1:
        st.caption(f"Latest: {last[:160]}")
    title = "Live build log (newest at bottom)" if hero else "Live build log"
    with st.expander(title, expanded=True):
        st.code("\n".join(tail) or "(waiting for first step…)", language=None)


def reattach(session_state, key: str, label: str, owner: str) -> str | None:
    """After a browser reconnect the new Streamlit session has no job id, so the page showed no
    progress although the build kept running (user report 2026-12-29). Give the session back the
    newest not-yet-consumed job with this label that the SAME user started. A job is consumed
    (clear_job) once a page has applied its result, so it is never applied twice."""
    have = session_state.get(key)
    if have:
        return have
    mine = [j for j in list(_JOBS.values()) if j.label == label and j.owner == owner]
    if not mine:
        return None
    job = max(mine, key=lambda j: j.started_at)
    session_state[key] = job.job_id
    return job.job_id


def get_job(job_id: str | None) -> CsrBuildJob | None:
    if not job_id:
        return None
    return _JOBS.get(job_id)


def poll_job(job_id: str | None) -> CsrBuildJob | None:
    job = get_job(job_id)
    if job is None or job.future is None:
        return job
    if job.status == "running" and job.future.done():
        exc = job.future.exception()
        if exc is not None:
            job.status = "error"
            job.error = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        elif job.status == "running":
            job.status = "done"
    return job


def clear_job(job_id: str) -> None:
    _JOBS.pop(job_id, None)