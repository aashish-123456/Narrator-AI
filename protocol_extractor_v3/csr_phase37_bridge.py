"""Phase A — wire ``phase37_telemetry`` into CSR Composer / export (instrumentation only)."""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any
from csr_exc import swallow

SESSION_BUILD_ID = "csr_e2e_build_id"
SESSION_MANIFEST = "csr_e2e_manifest"


def _telemetry():
    try:
        from phase37_performance_optimization import phase37_telemetry as mod
        return mod
    except Exception:
        return None


def install_llm_hooks() -> None:
    mod = _telemetry()
    if mod is not None:
        mod.install_hooks()


def enabled() -> bool:
    mod = _telemetry()
    return mod is not None and mod.phase37_enabled()


def begin_session_recorder(session: Any, label: str):
    """Start (or continue) a build-scoped recorder; returns recorder or None."""
    if not enabled():
        return None
    mod = _telemetry()
    assert mod is not None
    bid = ""
    try:
        bid = (session.get(SESSION_BUILD_ID) or "").strip()
    except Exception:
        bid = ""
    if not bid:
        bid = uuid.uuid4().hex[:16].lower()
        try:
            session[SESSION_BUILD_ID] = bid
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_phase37_bridge")
    rec = mod.BuildExecutionRecorder.start(label, build_id=bid)
    try:
        rec.note("session_label", label)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_phase37_bridge")
    return rec


def sync_mark(recorder, timer, *, role: str = "") -> None:
    """Push the latest ``BuildTimer`` stage row into the active recorder."""
    if recorder is None or not timer.stages:
        return
    row = timer.stages[-1]
    name = row.get("stage", "stage")
    if role:
        name = f"{role}/{name}"
    meta = {k: v for k, v in row.items() if k not in ("stage", "elapsed_s", "delta_s")}
    recorder.stage(name, delta_s=float(row.get("delta_s") or 0), **meta)


def finish_session_recorder(
    recorder,
    timer,
    session: Any,
    *,
    role: str,
) -> Path | None:
    if recorder is None:
        return None
    mod = _telemetry()
    assert mod is not None
    recorder.note(f"{role}_total_s", timer.total_s)
    recorder.note(f"{role}_label", timer.label)
    out_dir = recorder.finalize(timer.to_dict())
    manifest = _load_manifest(out_dir)
    manifest[role] = {
        "total_s": timer.total_s,
        "label": timer.label,
        "stages": list(timer.stages),
    }
    content_s = float(manifest.get("content", {}).get("total_s") or 0)
    export_s = float(manifest.get("export", {}).get("total_s") or 0)
    if content_s and export_s:
        manifest["e2e_total_s"] = round(content_s + export_s, 2)
    _write_manifest(out_dir, manifest)
    try:
        session[SESSION_MANIFEST] = manifest
        session["csr_phase37_build_dir"] = str(out_dir)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_phase37_bridge")
    return out_dir


def _load_manifest(out_dir: Path) -> dict[str, Any]:
    path = out_dir / "E2E_MANIFEST.json"
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"build_id": out_dir.name}


def _write_manifest(out_dir: Path, manifest: dict[str, Any]) -> None:
    manifest.setdefault("build_id", out_dir.name)
    (out_dir / "E2E_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")