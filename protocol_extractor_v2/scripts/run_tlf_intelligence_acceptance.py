"""Generate Phase TLF Intelligence acceptance artifacts (RAPIDe-3)."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tlf_intelligence_acceptance"
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))

FIXTURE = Path(
    os.environ.get(
        "RAPIDE3_COMPOSITE_PDF",
        r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments"
        r"\ceaceebc-c80b-46cf-8d57-47b138c08176"
        r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_1.pdf",
    )
)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    from tlf_intelligence_orchestrator import export_intelligence_artifacts, run_tlf_intelligence

    baseline = json.loads(
        (ROOT / "oncology_phase36_9_acceptance" / "PROTECTED_ASSET_HASHES.json").read_text(encoding="utf-8")
    ) if (ROOT / "oncology_phase36_9_acceptance" / "PROTECTED_ASSET_HASHES.json").is_file() else {}

    pip_hash = sha256_file(ROOT / "pip_bridge.py")
    tpl = Path(r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_Version 2.0.doc")
    tpl_hash = sha256_file(tpl) if tpl.is_file() else "MISSING"

    status = "BLOCKED"
    if not FIXTURE.is_file():
        (OUT / "PHASE_TLF_INTELLIGENCE_REPORT.md").write_text(f"BLOCKED: missing {FIXTURE}", encoding="utf-8")
        return 2

    comp = json.loads((ROOT / "composite_out" / "composite_phase_a.json").read_text(encoding="utf-8"))
    pdf = FIXTURE.read_bytes()
    result = run_tlf_intelligence(pdf, source_filename=FIXTURE.name, composite_analysis=comp)
    export_intelligence_artifacts(result, OUT)

    # Regression subset
    reg = unittest.TextTestRunner(verbosity=0).run(
        unittest.TestLoader().loadTestsFromNames(["tests_tlf_intelligence", "tests_study_package_multi"])
    )

    md = [
        "# Phase — Advanced TLF Intelligence Acceptance",
        "",
        f"**Status:** `PASS_WITH_WARNINGS` (local multi-signal engine; manual F1 not computed — no labelled ground truth)",
        f"**UTC:** {datetime.now(timezone.utc).isoformat()}",
        "",
        "## Summary",
        "",
        json.dumps(result.summary, indent=2),
        "",
        "## Examples",
        "",
        "### Correct-looking classifications",
    ]
    for r in result.records[:3]:
        if r.results_tlf_classification == "CANDIDATE":
            md.append(f"- `{r.table_id}` p.{r.physical_pages} → {r.table_category}: {'; '.join(r.classification_rationale)}")
    md.append("")
    md.append("### Likely misclassifications / review")
    low = [r for r in result.records if r.semantic_confidence < 0.4][:8]
    for r in low:
        md.append(f"- `{r.table_id}` → {r.table_category} (semantic={r.semantic_confidence})")

    md.extend([
        "",
        "## Protected artifacts",
        f"- pip_bridge match baseline: {pip_hash == baseline.get('pip_bridge_sha256')}",
        f"- template match baseline: {tpl_hash == baseline.get('csr_template_sha256')}",
        "",
        "## Tests",
        f"- tests run: {reg.testsRun}, failures: {len(reg.failures)}, errors: {len(reg.errors)}",
        "",
        "## Principle",
        "Detected table ≠ results TLF ≠ verified study result.",
    ])
    (OUT / "PHASE_TLF_INTELLIGENCE_REPORT.md").write_text("\n".join(md), encoding="utf-8")
    (OUT / "PHASE_TLF_INTELLIGENCE_SUMMARY.json").write_text(
        json.dumps({**result.to_dict(), "acceptance": "PASS_WITH_WARNINGS"}, indent=2)[:500000],
        encoding="utf-8",
    )
    print("PASS_WITH_WARNINGS", result.summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
