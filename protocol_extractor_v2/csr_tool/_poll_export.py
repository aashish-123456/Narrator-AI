"""Poll for CSR Word export completion."""
from __future__ import annotations

import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMING = ROOT / "csr_tool" / "_last_build_timing.json"
BUILDS = ROOT / "phase37_performance_optimization" / "builds"
OUT = ROOT / "csr_tool" / "_e2e_ui_build_result.json"


def load(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def main() -> int:
    t0 = time.time()
    for i in range(1800):
        d = load(TIMING)
        lab = d.get("label", "")
        if lab == "CSR Word export" and d.get("total_s"):
            print(f"DONE export {d['total_s']}s", flush=True)
            bid = (BUILDS / "latest_build_id.txt").read_text(encoding="utf-8").strip()
            man = load(BUILDS / bid / "E2E_MANIFEST.json")
            prev = load(OUT)
            prev["export_total_s"] = d["total_s"]
            prev["step3_complete"] = True
            if man.get("e2e_total_s"):
                prev["e2e_total_s"] = man["e2e_total_s"]
            prev["export_stages"] = d.get("stages")
            OUT.write_text(json.dumps(prev, indent=2), encoding="utf-8")
            return 0
        bid = (BUILDS / "latest_build_id.txt").read_text(encoding="utf-8").strip() if (BUILDS / "latest_build_id.txt").is_file() else ""
        man = load(BUILDS / bid / "E2E_MANIFEST.json") if bid else {}
        if man.get("export") and man.get("e2e_total_s"):
            print(f"DONE e2e {man['e2e_total_s']}s", flush=True)
            return 0
        if i % 15 == 0:
            print(f"[{int(time.time()-t0)}s] label={lab} total={d.get('total_s')}", flush=True)
        time.sleep(2)
    print("TIMEOUT", flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())