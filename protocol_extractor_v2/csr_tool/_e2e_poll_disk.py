"""Poll disk for Step 1 / export completion (UI build)."""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMING = ROOT / "csr_tool" / "_last_build_timing.json"
BUILDS = ROOT / "phase37_performance_optimization" / "builds"
START = ROOT / "csr_tool" / "_e2e_ui_build_start.txt"


def read_json(p: Path) -> dict:
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def main() -> int:
    start = START.read_text(encoding="utf-8").strip() if START.is_file() else ""
    t0 = time.time()
    last_total = 0.0
    for i in range(600):
        st = read_json(TIMING)
        label = st.get("label", "")
        total = st.get("total_s") or 0
        mtime = ""
        if TIMING.is_file():
            mtime = datetime.fromtimestamp(TIMING.stat().st_mtime, timezone.utc).isoformat()
        fresh = bool(mtime and start and mtime >= start[:19])
        stages = [x.get("stage") for x in st.get("stages", [])]

        if label == "CSR content" and "content_done" in stages and fresh and total > last_total:
            print(f"STEP1_DONE total={total} mtime={mtime}", flush=True)
            OUT = ROOT / "csr_tool" / "_e2e_step1_snapshot.json"
            OUT.write_text(json.dumps(st, indent=2), encoding="utf-8")
            return 0

        if label == "CSR Word export" and st.get("total_s") and fresh:
            print(f"EXPORT_DONE total={total} mtime={mtime}", flush=True)
            return 0

        bid_path = BUILDS / "latest_build_id.txt"
        if bid_path.is_file():
            bid = bid_path.read_text(encoding="utf-8").strip()
            man = read_json(BUILDS / bid / "E2E_MANIFEST.json")
            if man.get("export") and man.get("e2e_total_s"):
                print(f"E2E_DONE {man.get('e2e_total_s')} bid={bid}", flush=True)
                return 0

        if i % 15 == 0:
            print(
                f"[{int(time.time()-t0)}s] label={label} total={total} "
                f"fresh={fresh} stages_tail={stages[-1:] if stages else []}",
                flush=True,
            )
        time.sleep(2)
    print("TIMEOUT", flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())