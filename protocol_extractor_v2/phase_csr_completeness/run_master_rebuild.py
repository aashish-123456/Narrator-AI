"""Run phases 0–7: audits, CSR rebuild, reconciliations, validation."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = Path(sys.executable)
HERE = Path(__file__).resolve().parent


def _run_script(name: str, *, allow_fail: bool = False) -> int:
    path = HERE / name
    if not path.is_file():
        path = Path(name)
    print(f"\n=== {name} ===", flush=True)
    env = os.environ.copy()
    env.setdefault("CSR_EARLY_TLF_PLACEMENT", "1")
    env.setdefault("CSR_USE_LLM", "0")
    env.setdefault("PYTHONPATH", str(ROOT))
    pip_api = ROOT.parent / "pip-platform" / "apps" / "api"
    if pip_api.is_dir():
        env["PYTHONPATH"] = f"{pip_api}{os.pathsep}{env['PYTHONPATH']}"
    rc = subprocess.run([str(PY), str(path)], cwd=str(ROOT), env=env).returncode
    if rc != 0 and not allow_fail:
        print(f"FAILED {name} rc={rc}", file=sys.stderr)
    return rc


def main() -> int:
    order = [
        "run_phase0_audit.py",
        "run_phase1_package_intelligence.py",
        str(ROOT / "csr_tool" / "build_reference_csr.py"),
        "run_phase2_sections_1_9.py",
        "run_phase3_results_sections.py",
        "run_phase4_supporting.py",
        "run_phase5_assembly.py",
        "run_phase6_validation.py",
        "run_phase7_final_report.py",
    ]
    skip_build = os.environ.get("CSR_SKIP_BUILD", "").strip() in ("1", "true", "yes")
    for step in order:
        if skip_build and step.endswith("build_reference_csr.py"):
            print("Skipping CSR build (CSR_SKIP_BUILD=1)", flush=True)
            continue
        is_build = step.endswith("build_reference_csr.py")
        rc = _run_script(step, allow_fail=is_build)
        if is_build and rc != 0:
            print(
                "WARN: CSR build failed (often sqlite lock if Streamlit is running); "
                "continuing phases 2–7 with latest DOCX on disk.",
                flush=True,
            )
    print("\n=== Phases 0–7 complete ===", flush=True)
    print(f"Deliverables: {HERE}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())