"""Build-time regression / anomaly guards for the CSR build.

Targets the class of failure that produced the 380-min no-output run: a phase that
runs effectively forever (retry storm / hung backend) and a warm build whose total
balloons past baseline. These read the recorded timing artifact — they do NOT trigger
a real build — so they are CI-safe. Thresholds are generous regression ceilings, not SLAs,
and are overridable via env so they never block on a slow machine.

Run with the app interpreter + venv PYTHONPATH.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import csr_build_timing as cbt

_TIMING = Path(__file__).resolve().parent / "csr_tool" / "_last_build_timing.json"

# regression ceilings (seconds) — override with env for tuning / slower hardware
# Ceiling includes content + Word export in one recorded total (_last_build_timing.json).
WARM_TOTAL_BUDGET = float(os.getenv("CSR_WARM_TOTAL_BUDGET_S", "1500"))
PHASE_HANG_CEILING = float(os.getenv("CSR_PHASE_HANG_CEILING_S", "3600"))  # any single phase


def _load_timing() -> dict:
    if not _TIMING.is_file():
        pytest.skip(f"no recorded timing at {_TIMING} — run a build first")
    return json.loads(_TIMING.read_text(encoding="utf-8"))


def test_timing_artifact_shape():
    """A build must record attributable per-phase timing — the 380-min run was opaque
    precisely because phase timing wasn't captured."""
    t = _load_timing()
    assert "total_s" in t and isinstance(t["total_s"], (int, float))
    stages = t.get("stages") or []
    assert stages, "no per-stage timing recorded — slow phases are not attributable"
    for s in stages:
        assert "stage" in s and "delta_s" in s


def test_no_phase_hangs():
    """ANOMALY GUARD: no single phase may exceed the hang ceiling. A phase over ~1h is the
    signature of a retry storm / hung backend (the 380-min no-output failure mode)."""
    t = _load_timing()
    offenders = [(s["stage"], s["delta_s"]) for s in t.get("stages", [])
                 if float(s.get("delta_s", 0)) > PHASE_HANG_CEILING]
    assert not offenders, f"phase(s) exceeded {PHASE_HANG_CEILING}s (possible hang): {offenders}"


def test_warm_build_within_budget():
    """REGRESSION GUARD: warm content build total must stay under the ceiling. Baseline was
    ~425s; a jump past the budget means an optimization regressed or a new serial cost crept in."""
    t = _load_timing()
    total = float(t["total_s"])
    assert total <= WARM_TOTAL_BUDGET, (
        f"warm build total {total:.1f}s exceeds budget {WARM_TOTAL_BUDGET:.0f}s "
        f"(baseline ~425s) — check {_TIMING.name}")


def test_stage_delta_helper_reads_recorded_phase():
    """The timing accessor used by the report must resolve a recorded phase to a number."""
    t = _load_timing()
    first = (t.get("stages") or [{}])[0].get("stage")
    if not first:
        pytest.skip("no named stage to probe")
    assert isinstance(cbt.stage_delta(t, first), float)


def test_free_tier_worker_caps_not_blown():
    """Guards the free-tier 429-storm regression: the recorded worker counts must stay at the
    tuned-down values. A silent bump (e.g. CSR_TABLE_WORKERS->24) is what caused 2+hr builds."""
    t = _load_timing()
    workers = t.get("workers") or {}
    if not workers:
        pytest.skip("no worker counts recorded")
    tw = int(workers.get("CSR_TABLE_WORKERS", 0) or 0)
    assert tw <= 12, f"CSR_TABLE_WORKERS={tw} risks NVIDIA free-tier 429 storm (keep <=12)"


def test_global_serializer_is_single_worker():
    """INVARIANT: the build serializer stays max_workers=1 (single Word COM apartment).
    This is the known phase-serialization bottleneck AND the Word-COM safety constraint —
    a change here must be deliberate, so pin it."""
    import csr_ui_jobs
    pool = getattr(csr_ui_jobs, "_POOL", None)
    assert pool is not None
    assert pool._max_workers == 1, "csr_ui_jobs._POOL must stay single-worker (Word COM apartment)"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
