"""Per-stage wall times for CSR content + Word export (Composer, CLI)."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any


class BuildTimer:
    def __init__(self, label: str = "CSR") -> None:
        self.label = label
        self._t0 = time.perf_counter()
        self._last = self._t0
        self.stages: list[dict[str, Any]] = []

    def mark(self, name: str, **meta: Any) -> "BuildTimer":
        now = time.perf_counter()
        self.stages.append({
            "stage": name,
            "elapsed_s": round(now - self._t0, 2),
            "delta_s": round(now - self._last, 2),
            **meta,
        })
        self._last = now
        return self

    @property
    def total_s(self) -> float:
        return round(time.perf_counter() - self._t0, 2)

    def worker_env(self) -> dict[str, str]:
        keys = (
            "CSR_TABLE_WORKERS",
            "CSR_FIGURE_WORKERS",
            "CSR_BUNDLE_WORKERS",
            "CSR_TLF_INSERT_BATCH",
            "CSR_LLM_CONCURRENCY",
        )
        return {k: os.environ.get(k, "") for k in keys if os.environ.get(k)}

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "total_s": self.total_s,
            "stages": list(self.stages),
            "workers": self.worker_env(),
        }

    def summary_lines(self) -> list[str]:
        lines = [f"{self.label} total {self.total_s:.1f}s"]
        w = self.worker_env()
        if w:
            lines.append(
                "workers: "
                + ", ".join(f"{k.replace('CSR_', '').lower()}={v}" for k, v in w.items()))
        for row in self.stages:
            lines.append(f"  {row['delta_s']:7.1f}s  {row['stage']}")
        return lines

    def summary_md(self) -> str:
        hdr = "| Stage | Δ (s) | Cumulative (s) |\n|-------|-------|------------------|\n"
        rows = "".join(
            f"| {r['stage']} | {r['delta_s']:.1f} | {r['elapsed_s']:.1f} |\n" for r in self.stages)
        foot = f"\n**Total:** {self.total_s:.1f}s"
        w = self.worker_env()
        if w:
            foot += "  \n**Parallelism:** " + ", ".join(f"`{k}={v}`" for k, v in w.items())
        return hdr + rows + foot


def stage_delta(timing: dict | None, stage: str) -> float | None:
    """Return Δ seconds for a named stage from a BuildTimer.to_dict() payload."""
    if not timing:
        return None
    for row in timing.get("stages") or []:
        if row.get("stage") == stage:
            try:
                return float(row.get("delta_s", 0))
            except (TypeError, ValueError):
                return None
    return None


def composer_e2e_timing_md(
    content_timing: dict | None,
    export_timing: dict | None,
) -> str:
    """One summary: Step 1 (LLM) vs Step 3 (Word) wall time."""
    c_total = float((content_timing or {}).get("total_s") or 0)
    e_total = float((export_timing or {}).get("total_s") or 0)
    word_fill = stage_delta(export_timing, "word_fill_template")
    lines = [
        f"**End-to-end (last measured):** {c_total + e_total:.0f}s "
        f"(Step 1 LLM **{c_total:.0f}s** · Step 3 Word **{e_total:.0f}s**)",
    ]
    if word_fill is not None:
        lines.append(
            f"- Word `fill_template` alone: **{word_fill:.0f}s** "
            f"({100.0 * word_fill / e_total:.0f}% of export)" if e_total else
            f"- Word `fill_template` alone: **{word_fill:.0f}s**"
        )
    wp_stage = None
    for row in (export_timing or {}).get("stages") or []:
        if row.get("stage") == "word_fill_template":
            wp_stage = row
            break
    if wp_stage:
        parts = []
        for k in ("tlf_html_s", "tlf_insert_s", "insert_file_s", "tlf_html_cache_hit"):
            if wp_stage.get(k) is not None:
                parts.append(f"`{k}={wp_stage[k]}`")
        if parts:
            lines.append("- Last Word detail: " + ", ".join(parts))
    lines.append(
        "_Tip: run Step 1 once, then **Rebuild CSR** only — TLF summaries stay cached; "
        "Word HTML cache skips table HTML regen (`CSR_TLF_HTML_CACHE=1`). "
        "Keep **Export PDF during Word build** off for faster runs._"
    )
    return "\n\n".join(lines)


def write_report(timer: BuildTimer, path: Path | None = None) -> Path:
    path = path or Path(__file__).resolve().parent / "csr_tool" / "_last_build_timing.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(timer.to_dict(), indent=2), encoding="utf-8")
    return path


def merge_content_and_export_timing(
    export_timer: BuildTimer,
    *,
    build_path: Path | None = None,
    export_path: Path | None = None,
) -> Path:
    """Write e2e wall time into _last_build_timing.json for warm-build regression guards."""
    build_path = build_path or Path(__file__).resolve().parent / "csr_tool" / "_last_build_timing.json"
    export_path = export_path or Path(__file__).resolve().parent / "csr_tool" / "_last_export_timing.json"
    content: dict[str, Any] = {}
    if build_path.is_file():
        try:
            content = json.loads(build_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            content = {}
    export_s = float(export_timer.total_s)
    content_s = float(content.get("total_s") or 0)
    stages = list(content.get("stages") or [])
    stages.append({
        "stage": "word_export",
        "elapsed_s": round(content_s + export_s, 2),
        "delta_s": round(export_s, 2),
    })
    merged = {
        "label": "CLI e2e (content + Word)",
        "total_s": round(content_s + export_s, 2),
        "stages": stages,
        "workers": content.get("workers") or export_timer.worker_env(),
        "content_total_s": round(content_s, 2),
        "export_total_s": round(export_s, 2),
    }
    build_path.parent.mkdir(parents=True, exist_ok=True)
    build_path.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    write_report(export_timer, export_path)
    return build_path