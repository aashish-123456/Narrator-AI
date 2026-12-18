"""Aggregate latest Phase 37 Composer build telemetry into a single baseline report."""
from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_BUILDS = _ROOT / "phase37_performance_optimization" / "builds"
_OUT = Path(__file__).resolve().parents[2] / "phase38_1" / "COMPOSER_BUILD_BASELINE.json"


def _latest_by_label() -> dict[str, dict]:
    best: dict[str, tuple[float, dict]] = {}
    if not _BUILDS.is_dir():
        return {}
    for summary_path in _BUILDS.glob("*/summary.json"):
        try:
            data = json.loads(summary_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        label = (data.get("label") or data.get("timer", {}).get("label") or "").strip()
        if not label:
            continue
        total = float(data.get("total_s") or data.get("timer", {}).get("total_s") or 0)
        mtime = summary_path.stat().st_mtime
        prev = best.get(label)
        if prev is None or mtime > prev[0]:
            data["_build_dir"] = summary_path.parent.name
            data["_summary_path"] = str(summary_path)
            best[label] = (mtime, data)
    return {k: v[1] for k, v in best.items()}


def _word_fill_delta(export: dict) -> float | None:
    for row in export.get("timer", {}).get("stages") or export.get("stages") or []:
        if row.get("stage") == "word_fill_template":
            return float(row.get("delta_s", 0))
    return None


def main() -> int:
    by_label = _latest_by_label()
    content = by_label.get("CSR content") or {}
    export = by_label.get("CSR Word export") or {}
    payload = {
        "source": "phase37_performance_optimization/builds",
        "content_build": {
            "build_id": content.get("build_id") or content.get("_build_dir"),
            "total_s": content.get("total_s"),
            "stages": (content.get("timer") or {}).get("stages") or [],
            "workers": (content.get("timer") or {}).get("workers") or content.get("workers") or {},
        },
        "word_export": {
            "build_id": export.get("build_id") or export.get("_build_dir"),
            "total_s": export.get("total_s"),
            "word_fill_template_delta_s": _word_fill_delta(export),
            "stages": (export.get("timer") or {}).get("stages") or [],
            "workers": (export.get("timer") or {}).get("workers") or export.get("workers") or {},
        },
        "interpretation": {
            "typical_bottleneck": "word_fill_template (Word COM InsertFile for ~50+ TLFs)",
            "step1_llm_note": "Throttled when CSR_OPTIMIZED_BUILD=0 (see run_v2.cmd)",
        },
    }
    if content.get("total_s") and export.get("total_s"):
        payload["e2e_estimated_s"] = round(
            float(content["total_s"]) + float(export["total_s"]), 1)
    _OUT.parent.mkdir(parents=True, exist_ok=True)
    _OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {_OUT}")
    print(f"  content {payload['content_build'].get('total_s')}s")
    print(f"  export {payload['word_export'].get('total_s')}s "
          f"(word_fill {payload['word_export'].get('word_fill_template_delta_s')}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())