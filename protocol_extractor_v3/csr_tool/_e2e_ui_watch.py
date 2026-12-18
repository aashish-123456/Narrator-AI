"""Watch UI-triggered CSR build timings (files on disk)."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START = ROOT / "csr_tool" / "_e2e_ui_build_start.txt"
TIMING = ROOT / "csr_tool" / "_last_build_timing.json"
EXP_TIMING = ROOT / "csr_tool" / "_last_export_timing.json"
BUILDS = ROOT / "phase37_performance_optimization" / "builds"
OUT = ROOT / "csr_tool" / "_e2e_ui_build_result.json"


def read_json(p: Path) -> dict:
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def main() -> int:
    start_ts = START.read_text(encoding="utf-8").strip() if START.is_file() else ""
    t0 = time.time()
    result: dict = {"wall_start_utc": start_ts, "observed_at": datetime.now(timezone.utc).isoformat()}

    # Step 1: wait for timing file newer than start
    step1: dict = {}
    for i in range(50):
        st = read_json(TIMING)
        mtime = ""
        if TIMING.is_file():
            mtime = datetime.fromtimestamp(TIMING.stat().st_mtime, timezone.utc).isoformat()
        stages = [x.get("stage") for x in st.get("stages", [])]
        fresh = bool(mtime and start_ts and mtime >= start_ts[:19])
        if "content_done" in stages and fresh:
            step1 = st
            result["step1_seconds"] = st.get("total_s")
            result["step1_stages"] = st.get("stages")
            result["step1_finished_mtime"] = mtime
            break
        if i % 2 == 0:
            print(f"[step1] {i*30}s mtime={mtime} total={st.get('total_s')} stages={stages[-2:]}")
        time.sleep(30)
    else:
        result["step1_error"] = "timeout"
        OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
        return 1

    result["step1_wall_s"] = round(time.time() - t0, 1)

    # Step 3: wait for export timing
    t_exp0 = time.time()
    for i in range(120):
        st = read_json(EXP_TIMING)
        mtime = ""
        if EXP_TIMING.is_file():
            mtime = datetime.fromtimestamp(EXP_TIMING.stat().st_mtime, timezone.utc).isoformat()
        if st.get("label") == "CSR Word export" and st.get("total_s"):
            result["export_seconds"] = st.get("total_s")
            result["export_stages"] = st.get("stages")
            result["export_finished_mtime"] = mtime
            break
        if i % 2 == 0:
            print(f"[export] {i*30}s mtime={mtime} total={st.get('total_s')} label={st.get('label')}")
        time.sleep(30)
    else:
        # fallback: E2E manifest
        bid = (BUILDS / "latest_build_id.txt").read_text().strip() if (BUILDS / "latest_build_id.txt").is_file() else ""
        man = read_json(BUILDS / bid / "E2E_MANIFEST.json") if bid else {}
        if man.get("e2e_total_s"):
            result["e2e_manifest"] = man
        else:
            result["export_error"] = "timeout"
    result["export_wall_s"] = round(time.time() - t_exp0, 1)
    result["total_wall_s"] = round(time.time() - t0, 1)
    c = result.get("step1_seconds") or 0
    e = result.get("export_seconds") or result.get("e2e_manifest", {}).get("e2e_total_s") or 0
    if c and e and not result.get("e2e_manifest", {}).get("e2e_total_s"):
        result["sum_measured_s"] = round(float(c) + float(e), 1)
    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("DONE", json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())