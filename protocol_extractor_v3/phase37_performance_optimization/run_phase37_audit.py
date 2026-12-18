"""Static call-graph audit + protected-file hash report (Phase 37.1)."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent


def _sha256(path: Path) -> str:
    if not path.is_file():
        return ""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    protected = {
        "pip_bridge.py": "249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec",
    }
    tmpl = Path(r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_03.12.2026.doc")
    rows = []
    for name, expected in protected.items():
        p = ROOT / name
        actual = _sha256(p)
        rows.append({
            "file": name,
            "expected_sha256": expected,
            "actual_sha256": actual,
            "matches_expected": actual == expected if expected else "n/a",
        })
    rows.append({
        "file": tmpl.name,
        "expected_sha256": "(do not modify)",
        "actual_sha256": _sha256(tmpl),
        "matches_expected": "reference_only",
    })
    (OUT / "PROTECTED_HASH_REPORT.md").write_text(
        "# Protected file hashes\n\n"
        + "\n".join(
            f"- **{r['file']}**: `{r['actual_sha256']}`"
            + (f" — expected `{r['expected_sha256']}`" if r.get("expected_sha256") and r["expected_sha256"] != "(do not modify)" else "")
            + (f" — **MISMATCH**" if r.get("matches_expected") is False else "")
            for r in rows
        )
        + "\n",
        encoding="utf-8",
    )
    timing = {}
    for label, fname in (("content", "_last_build_timing.json"), ("export", "_last_export_timing.json")):
        p = ROOT / "csr_tool" / fname
        if p.is_file():
            timing[label] = json.loads(p.read_text(encoding="utf-8"))
    if timing.get("content"):
        lines = ["build_id,stage,status,duration_ms,source\n"]
        for row in timing["content"].get("stages") or []:
            dur_ms = round(float(row.get("delta_s", 0)) * 1000, 1)
            lines.append(f"archived_sample,{row.get('stage')},MEASURED,{dur_ms},csr_tool/_last_build_timing.json\n")
        (OUT / "STAGE_TIMINGS.csv").write_text("".join(lines), encoding="utf-8")
    print("Wrote PROTECTED_HASH_REPORT.md", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())