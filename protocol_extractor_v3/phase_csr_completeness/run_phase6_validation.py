"""Phase 6 — Structural / source validation reports."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from _phase_common import OUT, pick_csr, docx_metrics, docx_text, BUILD_REPORT

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent


def run() -> None:
    csr = pick_csr()
    m = docx_metrics(csr)
    text = docx_text(csr)

    checks = [
        ("PHA022121-C306 in docx", "PHA022121-C306" in text),
        ("No [Study number] placeholder", "[Study number]" not in text),
        ("§2 Synopsis present", "SYNOPSIS" in text.upper()),
        ("§9.3.1 Inclusion heading", "INCLUSION CRITERIA" in text.upper()),
        ("w:tbl >= 12", m["w_tbl"] >= 12),
        ("Table S* captions >= 5", m["table_s"] >= 5),
    ]
    passed = sum(1 for _, ok in checks if ok)
    status = "PASS" if passed == len(checks) else ("PASS_WITH_WARNINGS" if passed >= 4 else "FAIL")

    (OUT / "VISUAL_INSPECTION_REPORT.md").write_text(
        "# Visual / structural inspection (automated)\n\n"
        + "\n".join(f"- [{'x' if ok else ' '}] {name}" for name, ok in checks)
        + f"\n\n**Overall:** {status}\n",
        encoding="utf-8",
    )

    trace_rows = [{
        "artifact": csr.name,
        "source_protocol": "combined upload (amendment 4.1 isolated for extract)",
        "source_tlf": "Tables_and_figures.pdf",
        "chars": m["chars"],
        "tables": m["w_tbl"],
    }]
    from _phase_common import write_csv
    write_csv(OUT / "SOURCE_TRACEABILITY.csv", trace_rows)

    # refresh section coverage for current docx
    subprocess.run(
        [sys.executable, str(HERE / "run_phase0_audit.py")],
        cwd=str(ROOT),
        check=False,
    )

    build_note = ""
    if BUILD_REPORT.is_file():
        build_note = BUILD_REPORT.read_text(encoding="utf-8")[:2000]
    (OUT / "TEST_EXECUTION_REPORT.txt").write_text(
        f"Phase 6 validation at {csr}\nStatus: {status}\nPassed {passed}/{len(checks)}\n\nBuild report:\n{build_note}\n",
        encoding="utf-8",
    )
    (OUT / "PHASE_6_VALIDATION.md").write_text(f"# Phase 6\n\n**Status:** {status}\n", encoding="utf-8")
    print(f"Phase 6 validation: {status}")


if __name__ == "__main__":
    run()