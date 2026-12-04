"""Phase 37.12 — lightweight performance panel for CSR Composer."""
from __future__ import annotations

import json
from pathlib import Path


def render_performance_panel() -> None:
    import streamlit as st

    root = Path(__file__).resolve().parent
    builds = root / "builds"
    latest_id = ""
    try:
        latest_id = (builds / "latest_build_id.txt").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    timing_path = root.parent / "csr_tool" / "_last_build_timing.json"
    timing = {}
    if timing_path.is_file():
        try:
            timing = json.loads(timing_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            timing = {}
    e2e = st.session_state.get("csr_e2e_manifest") or {}

    with st.expander("Phase 37 — build performance (instrumentation)", expanded=False):
        if latest_id:
            st.caption(f"Build ID: `{latest_id}` · artifacts in `phase37_performance_optimization/builds/`")
        if e2e.get("e2e_total_s"):
            st.markdown(
                f"**E2E (content + export): {e2e['e2e_total_s']}s** "
                f"(content {e2e.get('content', {}).get('total_s', '?')}s · "
                f"export {e2e.get('export', {}).get('total_s', '?')}s)")
        if timing.get("stages"):
            st.markdown(timing.get("label", "CSR") + f" — **{timing.get('total_s', '?')}s** total")
            for row in timing["stages"]:
                st.caption(f"{row.get('delta_s', '?')}s — {row.get('stage')}")
            w = timing.get("workers") or {}
            if w:
                st.caption("Workers: " + ", ".join(f"`{k}={v}`" for k, v in w.items()))
        stage_csv = root / "STAGE_TIMINGS.csv"
        if stage_csv.is_file():
            st.caption(f"Latest stage CSV mirrored to `{stage_csv.parent.name}/`")
        st.caption(
            "LLM token rows: `TOKEN_CONSUMPTION.csv` · disable with `CSR_PHASE37=0` or "
            "`CSR_PHASE37_LLM_HOOK=0`.")
        if not latest_id and not timing and not e2e:
            st.caption("Run Step 1 then Build CSR — timings and LLM calls record automatically.")