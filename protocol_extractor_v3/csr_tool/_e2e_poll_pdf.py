"""Poll for CSR Word export + PDF in Downloads."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMING = ROOT / "csr_tool" / "_last_build_timing.json"
OUT = ROOT / "csr_tool" / "_e2e_ui_build_result.json"
START = ROOT / "csr_tool" / "_e2e_ui_build_start.txt"
DL = Path.home() / "Downloads"


def load(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def newest_pdf() -> Path | None:
    hits = sorted(DL.glob("*_CSR_*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
    return hits[0] if hits else None


def main() -> int:
    start = START.read_text(encoding="utf-8").strip() if START.is_file() else ""
    t0 = time.time()
    result = {"wall_start_utc": start, "status": "running"}
    for i in range(2400):
        d = load(TIMING)
        lab = d.get("label", "")
        pdf = newest_pdf()
        pdf_fresh = False
        if pdf and start:
            mt = datetime.fromtimestamp(pdf.stat().st_mtime, tz=timezone.utc).isoformat()
            pdf_fresh = mt >= start[:19]
        if lab == "CSR Word export" and d.get("total_s"):
            result["export_total_s"] = d["total_s"]
            result["export_stages"] = d.get("stages")
        if pdf_fresh:
            result["pdf_path"] = str(pdf)
            result["pdf_bytes"] = pdf.stat().st_size
            result["status"] = "complete"
            result["wall_total_s"] = round(time.time() - t0, 1)
            step = load(ROOT / "csr_tool" / "_e2e_step1_snapshot.json")
            if step.get("total_s"):
                result["step1_total_s"] = step["total_s"]
            if result.get("export_total_s") and result.get("step1_total_s"):
                result["e2e_total_s"] = round(
                    float(result["step1_total_s"]) + float(result["export_total_s"]), 1)
            OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
            print("PDF", pdf, pdf.stat().st_size, flush=True)
            return 0
        if i % 30 == 0:
            print(f"[{int(time.time()-t0)}s] label={lab} pdf={pdf.name if pdf else None}", flush=True)
        time.sleep(2)
    result["status"] = "timeout"
    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())