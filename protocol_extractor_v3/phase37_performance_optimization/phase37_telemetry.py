"""Phase 37 — build execution telemetry (stage timings, optional LLM audit).

Does not modify ``pip_bridge.py`` on disk; optional runtime wrap of ``_ORIG_JSON`` when enabled.
"""
from __future__ import annotations

import csv
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
BUILDS_DIR = Path(__file__).resolve().parent / "builds"

_ACTIVE: "BuildExecutionRecorder | None" = None
_ACTIVE_LOCK = threading.Lock()
_HOOKED = False


def phase37_enabled() -> bool:
    return os.environ.get("CSR_PHASE37", "1").strip().lower() not in ("0", "false", "no", "off")


def llm_hook_enabled() -> bool:
    return os.environ.get("CSR_PHASE37_LLM_HOOK", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def active_recorder() -> "BuildExecutionRecorder | None":
    return _ACTIVE


@dataclass
class BuildExecutionRecorder:
    build_id: str
    label: str
    started_at: float = field(default_factory=time.perf_counter)
    stages: list[dict[str, Any]] = field(default_factory=list)
    llm_calls: list[dict[str, Any]] = field(default_factory=list)
    tokens: list[dict[str, Any]] = field(default_factory=list)
    repeated: list[dict[str, Any]] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    _last: float = field(default_factory=time.perf_counter)

    @classmethod
    def start(cls, label: str, *, build_id: str | None = None) -> "BuildExecutionRecorder":
        global _ACTIVE
        bid = (build_id or uuid.uuid4().hex[:16]).lower()
        rec = cls(build_id=bid, label=label)
        _load_prior_stages(rec)
        with _ACTIVE_LOCK:
            _ACTIVE = rec
        BUILDS_DIR.mkdir(parents=True, exist_ok=True)
        (BUILDS_DIR / "latest_build_id.txt").write_text(bid, encoding="utf-8")
        return rec

    def note(self, key: str, value: Any) -> None:
        self.meta[key] = value

    def stage(self, name: str, *, delta_s: float | None = None, status: str = "COMPLETED", **meta: Any) -> None:
        now = time.perf_counter()
        if delta_s is None:
            delta_s = now - self._last
        self._last = now
        elapsed_ms = round((now - self.started_at) * 1000, 1)
        row = {
            "build_id": self.build_id,
            "stage": name,
            "status": status,
            "start_ms": round((now - self.started_at - delta_s) * 1000, 1),
            "duration_ms": round(float(delta_s) * 1000, 1),
            "elapsed_ms": elapsed_ms,
            **{k: v for k, v in meta.items() if v is not None},
        }
        mem = _sample_memory_mb()
        if mem is not None:
            row["memory_mb"] = mem
        self.stages.append(row)

    def record_llm(
        self,
        *,
        model: str = "",
        provider: str = "",
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        duration_ms: float | None = None,
        prompt_chars: int = 0,
        has_images: bool = False,
        cache_hit: bool = False,
        retry_count: int = 0,
        status: str = "COMPLETE",
        error: str = "",
    ) -> None:
        row = {
            "build_id": self.build_id,
            "model": model,
            "provider": provider,
            "input_tokens": input_tokens if input_tokens is not None else "",
            "output_tokens": output_tokens if output_tokens is not None else "",
            "duration_ms": round(duration_ms, 1) if duration_ms is not None else "",
            "prompt_chars": prompt_chars,
            "has_images": int(bool(has_images)),
            "cache_hit": int(bool(cache_hit)),
            "retry_count": retry_count,
            "status": status,
            "error": (error or "")[:200],
        }
        self.llm_calls.append(row)
        if input_tokens is not None or output_tokens is not None:
            self.tokens.append(
                {
                    "build_id": self.build_id,
                    "model": model,
                    "provider": provider,
                    "input_tokens": input_tokens if input_tokens is not None else "",
                    "output_tokens": output_tokens if output_tokens is not None else "",
                    "measured": int(input_tokens is not None and output_tokens is not None),
                }
            )

    def record_repeated_process(self, process: str, count: int, *, note: str = "") -> None:
        self.repeated.append(
            {
                "build_id": self.build_id,
                "process": process,
                "invocation_count": count,
                "note": note,
            }
        )

    def finalize(self, timer_dict: dict[str, Any] | None = None) -> Path:
        out_dir = BUILDS_DIR / self.build_id
        out_dir.mkdir(parents=True, exist_ok=True)
        summary = {
            "build_id": self.build_id,
            "label": self.label,
            "total_s": round(time.perf_counter() - self.started_at, 2),
            "timer": timer_dict,
            "meta": self.meta,
            "workers": timer_dict.get("workers") if timer_dict else {},
        }
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        _write_csv(out_dir / "STAGE_TIMINGS.csv", self.stages, [
            "build_id", "stage", "status", "duration_ms", "elapsed_ms", "memory_mb",
        ])
        _write_csv(out_dir / "LLM_CALL_AUDIT.csv", self.llm_calls, [
            "build_id", "model", "provider", "input_tokens", "output_tokens",
            "duration_ms", "prompt_chars", "has_images", "cache_hit", "retry_count", "status", "error",
        ])
        _write_csv(out_dir / "TOKEN_CONSUMPTION.csv", self.tokens, [
            "build_id", "model", "provider", "input_tokens", "output_tokens", "measured",
        ])
        _write_csv(out_dir / "REPEATED_PROCESSING_REPORT.csv", self.repeated, [
            "build_id", "process", "invocation_count", "note",
        ])
        mem_rows = [_memory_profile_row(self.build_id)]
        _write_csv(out_dir / "MEMORY_PROFILE.csv", mem_rows, [
            "build_id", "peak_rss_mb", "sample_method", "note",
        ])
        # Mirror latest into package root for dashboards
        pkg = Path(__file__).resolve().parent
        for name in (
            "STAGE_TIMINGS.csv",
            "LLM_CALL_AUDIT.csv",
            "TOKEN_CONSUMPTION.csv",
            "REPEATED_PROCESSING_REPORT.csv",
            "MEMORY_PROFILE.csv",
        ):
            src = out_dir / name
            if src.is_file():
                try:
                    (pkg / name).write_bytes(src.read_bytes())
                except OSError:
                    pass
        global _ACTIVE
        with _ACTIVE_LOCK:
            if _ACTIVE is self:
                _ACTIVE = None
        return out_dir


def _load_prior_stages(rec: BuildExecutionRecorder) -> None:
    """Append stages from a prior finalize (Step 1 → Step 3 same build_id)."""
    path = BUILDS_DIR / rec.build_id / "STAGE_TIMINGS.csv"
    if not path.is_file():
        return
    try:
        with path.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                rec.stages.append(dict(row))
    except Exception:
        pass


def _write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in columns})


def _sample_memory_mb() -> float | None:
    try:
        import psutil

        return round(psutil.Process().memory_info().rss / (1024 * 1024), 1)
    except Exception:
        return None


def _memory_profile_row(build_id: str) -> dict[str, Any]:
    mb = _sample_memory_mb()
    return {
        "build_id": build_id,
        "peak_rss_mb": mb if mb is not None else "",
        "sample_method": "psutil.Process().memory_info().rss" if mb is not None else "unavailable",
        "note": "" if mb is not None else "psutil not installed or sampling failed",
    }


def install_hooks() -> None:
    """Runtime LLM audit (does not edit pip_bridge.py)."""
    global _HOOKED
    if _HOOKED or not phase37_enabled() or not llm_hook_enabled():
        return
    try:
        import pip_bridge as pb
    except Exception:
        return
    if getattr(pb, "_PHASE37_TELEMETRY", False):
        _HOOKED = True
        return
    _real: Callable = pb._ORIG_JSON

    async def _wrapped(self, *, system="", prompt="", images=None, max_tokens=4096):
        rec = active_recorder()
        t0 = time.perf_counter()
        status = "COMPLETE"
        err = ""
        try:
            resp = await _real(self, system=system, prompt=prompt, images=images, max_tokens=max_tokens)
            if rec is not None:
                itok = getattr(resp, "input_tokens", None)
                otok = getattr(resp, "output_tokens", None)
                rec.record_llm(
                    model=str(getattr(resp, "model", "") or ""),
                    provider=str(getattr(resp, "provider", "") or ""),
                    input_tokens=int(itok) if itok is not None else None,
                    output_tokens=int(otok) if otok is not None else None,
                    duration_ms=(time.perf_counter() - t0) * 1000,
                    prompt_chars=len((prompt or "") + (system or "")),
                    has_images=bool(images),
                    status=status,
                )
            return resp
        except Exception as e:
            status = "PROVIDER_ERROR"
            err = f"{type(e).__name__}: {e}"
            if rec is not None:
                rec.record_llm(
                    model=str(getattr(getattr(self, "provider", None), "model", "") or ""),
                    provider=str(getattr(getattr(self, "provider", None), "name", "") or ""),
                    duration_ms=(time.perf_counter() - t0) * 1000,
                    prompt_chars=len((prompt or "") + (system or "")),
                    has_images=bool(images),
                    status=status,
                    error=err,
                )
            raise

    pb._ORIG_JSON = _wrapped  # type: ignore[method-assign]
    pb._PHASE37_TELEMETRY = True
    _HOOKED = True