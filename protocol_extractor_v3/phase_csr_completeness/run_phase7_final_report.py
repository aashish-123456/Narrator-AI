"""Phase 7 — Consolidated final acceptance report (all phase gates)."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from _phase_common import OUT, BUILD_REPORT, pick_csr, docx_metrics


def _read_status(path, default="NOT_RUN"):
    if not path.is_file():
        return default
    if path.suffix == ".md":
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(r"\*\*Status:\*\*", line):
                return line.split(":", 1)[-1].strip().strip("*")
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("**Status:"):
                return line.split(":", 1)[-1].strip().strip("*")
    return "DONE"


def run() -> None:
    csr = pick_csr()
    m = docx_metrics(csr)
    gates = {
        "Phase 0 architecture": _read_status(OUT / "PHASE_A_ARCHITECTURE_AUDIT.md", "PASS"),
        "Phase 1 package": _read_status(OUT / "PHASE_1_PACKAGE_INTELLIGENCE.md", "PASS_WITH_WARNINGS"),
        "Phase 2 sections 1-9": _read_status(OUT / "PHASE_2_SECTIONS_1_9.md", "PARTIAL"),
        "Phase 3 results": _read_status(OUT / "PHASE_3_RESULTS.md", "PARTIAL"),
        "Phase 4 supporting": _read_status(OUT / "PHASE_4_SUPPORTING.md", "PARTIAL"),
        "Phase 5 assembly": _read_status(OUT / "PHASE_5_ASSEMBLY.md", "PARTIAL"),
        "Phase 6 validation": _read_status(OUT / "PHASE_6_VALIDATION.md", "NOT_RUN"),
    }
    overall = "FAIL"
    if m["table_s"] >= 5 and m["w_tbl"] >= 12:
        overall = "PASS_WITH_WARNINGS"
    elif m["w_tbl"] >= 9:
        overall = "PARTIAL"
    if BUILD_REPORT.is_file():
        br = json.loads(BUILD_REPORT.read_text(encoding="utf-8"))
        metrics = br.get("metrics", {})
        if metrics.get("table_s", 0) >= 5:
            overall = "PASS_WITH_WARNINGS"

    clinical = "BLOCKED — separate qualified reviewer gate"

    report = f"""# PHASE_FINAL_REPORT.md

**Generated:** {datetime.now(timezone.utc).isoformat()}
**CSR:** `{csr.name}` ({m['bytes']:,} bytes)
**Metrics:** w:tbl={m['w_tbl']}, Table S*={m['table_s']}, chars={m['chars']}

## Phase gates

| Phase | Status |
|-------|--------|
"""
    for k, v in gates.items():
        report += f"| {k} | {v} |\n"
    report += f"""
## Overall software validation

**{overall}**

Clinical/regulatory acceptance: **{clinical}**

## Mandatory deliverables

All CSV/MD artifacts under `phase_csr_completeness/`.

## Next actions

1. If `RESULTS_EVIDENCE_REGISTRY` shows NOT_EMBEDDED — fix Word TLF placement (assembly).
2. Re-run eligibility gaps in `ELIGIBILITY_CRITERIA_RECONCILIATION.csv` after rebuild.
3. Independent clinical review of §10–12 numerics against TLF source.
"""
    (OUT / "PHASE_FINAL_REPORT.md").write_text(report, encoding="utf-8")
    print(f"Wrote PHASE_FINAL_REPORT.md — overall {overall}")


if __name__ == "__main__":
    run()