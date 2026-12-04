"""Poll UI disk artifacts after CSR build; exit when E2E manifest complete."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START = ROOT / "csr_tool" / "_e2e_ui_build_start.txt"
TIMING = ROOT / "csr_tool" / "_last_build_timing.json"
BUILDS = ROOT / "phase37_performance_optimization" / "builds"
OUT = ROOT / "csr_tool" / "_e2e_ui_build_result.json"
STEP1_SAVE = ROOT / "csr_tool" / "_e2e_step1_snapshot.json"


def load(p: Path) -> dict:
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def main() -> int:
    start = START.read_text(encoding="utf-8").strip() if START.is_file() else ""
    t_wall0 = time.time()
    step1_total = None
    export_total = None

    for i in range(2700):
        st = load(TIMING)
        label = st.get("label", "")
        mtime = datetime.fromtimestamp(TIMING.stat().st_mtime, tz=timezone.utc).isoformat() if TIMING.is_file() else ""
        fresh = bool(start and mtime >= start[:19])

        if label == "CSR content" and fresh and st.get("total_s"):
            if step1_total is None or st["total_s"] != step1_total:
                step1_total = st["total_s"]
                STEP1_SAVE.write_text(json.dumps(st, indent=2), encoding="utf-8")
                print(f"STEP1 {step1_total}s", flush=True)

        if label == "CSR Word export" and st.get("total_s"):
            export_total = st["total_s"]
            print(f"EXPORT {export_total}s", flush=True)
            break

        bid = (BUILDS / "latest_build_id.txt").read_text(encoding="utf-8").strip() if (BUILDS / "latest_build_id.txt").is_file() else ""
        man = load(BUILDS / bid / "E2E_MANIFEST.json") if bid else {}
        if man.get("export") and man.get("e2e_total_s"):
            step1_total = step1_total or man.get("content", {}).get("total_s")
            export_total = man["export"].get("total_s")
            print(f"E2E {man['e2e_total_s']}s", flush=True)
            result = {
                "status": "complete",
                "wall_start_utc": start,
                "wall_total_s": round(time.time() - t_wall0, 1),
                "step1_total_s": step1_total,
                "export_total_s": export_total,
                "e2e_total_s": man["e2e_total_s"],
                "build_id": bid,
                "e2e_manifest": man,
            }
            OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
            return 0

        if i % 30 == 0:
            print(f"[{int(time.time()-t_wall0)}s] label={label} total={st.get('total_s')} fresh={fresh}", flush=True)
        time.sleep(2)

    result = {
        "status": "timeout" if not export_total else "export_only",
        "wall_start_utc": start,
        "wall_total_s": round(time.time() - t_wall0, 1),
        "step1_total_s": step1_total,
        "export_total_s": export_total,
    }
    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())