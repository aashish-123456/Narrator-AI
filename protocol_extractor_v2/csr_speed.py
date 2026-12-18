"""CSR build env: default is full-quality parallel assembly (Composer, CLI, export prep).

Default runs every step (table summaries, evidence routing, figure narratives) in parallel.
Only ``CSR_FAST_BUILD=1`` skips summaries/router/figure LLM. ``CSR_OPTIMIZED_BUILD=0`` lowers
parallelism only — it does not skip work.
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable
from csr_exc import swallow

_TRUTHY = frozenset({"1", "true", "yes", "on"})


def _truthy(val: str) -> bool:
    return (val or "").strip().lower() in _TRUTHY


def env_fast() -> bool:
    return _truthy(os.environ.get("CSR_FAST_BUILD", ""))


_FALSY = frozenset({"0", "false", "no", "off"})


def _falsy(val: str) -> bool:
    return (val or "").strip().lower() in _FALSY


def env_optimized_disabled() -> bool:
    return _falsy(os.environ.get("CSR_OPTIMIZED_BUILD", ""))


# Free-tier-safe concurrency: ~6 concurrent NVIDIA calls stays under the 429 threshold. Above
# this the free tier 429-storms, and the retry backoff turns a ~90-min build into 4+ hours (the
# observed 240+-min Composer run). These are the same values the CLI/UI launchers set explicitly.
_FREETIER_CAPS = {
    "CSR_TABLE_WORKERS": "6",
    "CSR_FIGURE_WORKERS": "6",
    "CSR_LLM_CONCURRENCY": "6",
    "CSR_BUNDLE_WORKERS": "1",
    "PIP_VISION_CONCURRENCY": "4",
    "CSR_TLF_INSERT_BATCH": "3",
}


def _freetier_active() -> bool:
    """True when the build runs on the NVIDIA free tier with its rate-limit guard ON (the default
    for provider=nvidia). The free tier 429-storms above ~6 concurrent calls -- the documented
    cause of a ~90-min build ballooning past 4 hours. Set ``CSR_FREETIER_CAPS=0`` to opt out
    (e.g. a paid NVIDIA key with higher limits)."""
    if os.environ.get("CSR_LLM_PROVIDER", "").strip().lower() != "nvidia":
        return False
    return not _falsy(os.environ.get("CSR_FREETIER_CAPS", "1"))


def apply_freetier_caps() -> bool:
    """Pin every concurrency knob to free-tier-safe values on the NVIDIA free tier, so NO path can
    re-open the 429 storm: not a bare launcher, not csr_assembly's CSR_TABLE_WORKERS fallback of
    24, not an 'optimized' toggle bumping to 24-30. Uses setdefault, so an explicit launcher/.env
    value always wins; also pins HIGH_PARALLEL/OPTIMIZED off (which makes is_optimized_build and
    high_parallel_enabled return False downstream). No-op off the free tier. Returns whether it
    applied -- callers short-circuit their own worker-bumping when True."""
    if not _freetier_active():
        return False
    for _k, _v in _FREETIER_CAPS.items():
        os.environ.setdefault(_k, _v)
    os.environ.setdefault("CSR_HIGH_PARALLEL", "0")
    os.environ.setdefault("CSR_OPTIMIZED_BUILD", "0")
    return True


def is_optimized_build(session=None) -> bool:
    """Default build path unless fast mode, ``CSR_OPTIMIZED_BUILD=0``, or the NVIDIA free tier
    (which must stay at low parallelism to avoid a 429 storm)."""
    if is_fast_build(session):
        return False
    if _freetier_active():
        return False
    return not env_optimized_disabled()


def is_fast_build(session=None) -> bool:
    """Draft mode — only when ``CSR_ALLOW_FAST_BUILD=1`` (ignores stray ``CSR_FAST_BUILD``)."""
    if not _truthy(os.environ.get("CSR_ALLOW_FAST_BUILD", "")):
        return bool(session.get("csr_fast_build")) if session is not None and "csr_fast_build" in session else False
    if session is not None and "csr_fast_build" in session:
        return bool(session.get("csr_fast_build"))
    if env_fast():
        return True
    if session is not None:
        return bool(session.get("csr_fast_build", False))
    return False


def table_summary_fallback(item) -> str:
    """Deterministic one-line table summary when LLM summarisation is skipped."""
    md = (getattr(item, "markdown", None) or "").strip()
    name = (getattr(item, "name", None) or "").strip()
    if md:
        for line in md.splitlines():
            line = line.strip()
            if line and not line.startswith("|"):
                return line[:480]
        if "|" in md:
            first_row = next((ln for ln in md.splitlines() if "|" in ln), "")
            cells = [c.strip() for c in first_row.strip("|").split("|") if c.strip()]
            if cells:
                return (name + ": " if name else "") + "; ".join(cells[:6])[:480]
    return name or "Table"


def parallel_table_summaries(
    items,
    summarize_fn: Callable[[Any], str],
    *,
    progress=None,
    n_total: int | None = None,
) -> None:
    """Apply ``summarize_fn`` to each item concurrently (respects CSR_TABLE_WORKERS)."""
    n_total = n_total or len(items) or 1
    if not items:
        return
    try:
        workers = max(1, min(int(os.environ.get("CSR_TABLE_WORKERS", "8")), len(items)))
    except ValueError:
        workers = min(8, len(items))
    done = 0
    if workers == 1 or len(items) == 1:
        for it in items:
            try:
                it.summary = summarize_fn(it) or ""
            except Exception:
                it.summary = table_summary_fallback(it)
            done += 1
            if progress:
                progress(done / n_total, f"Table summaries… {done}/{len(items)}")
        return
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(summarize_fn, it): it for it in items}
        for fut in as_completed(futs):
            it = futs[fut]
            try:
                it.summary = fut.result() or ""
            except Exception:
                it.summary = table_summary_fallback(it)
            if not (it.summary or "").strip():
                it.summary = table_summary_fallback(it)
            done += 1
            if progress:
                progress(done / n_total, f"Table summaries… {done}/{len(items)}")


def bundle_workers() -> int:
    # On the NVIDIA free tier, run section bundles (§9/§12/§11.5) one at a time: each fires several
    # LLM calls, so 3 in parallel multiplies concurrent calls past the free-tier 429 threshold.
    if _freetier_active():
        return 1
    try:
        return max(1, min(4, int(os.environ.get("CSR_BUNDLE_WORKERS", "3"))))
    except ValueError:
        return 3


def skip_table_summary() -> bool:
    """Only the explicit fast-draft mode skips LLM table summaries."""
    return is_fast_build()


def skip_router_llm() -> bool:
    return is_fast_build()


def ensure_full_quality_steps() -> None:
    """Default CSR path: every step runs (summaries, routing, figure narratives)."""
    for key in ("CSR_FAST_BUILD", "CSR_SKIP_TABLE_SUMMARY", "CSR_SKIP_ROUTER_LLM"):
        os.environ.pop(key, None)
    os.environ["CSR_EXPLAIN_FIGURES"] = "1"


def high_parallel_enabled() -> bool:
    """24–30 table workers for LLM-heavy steps (default on; set ``CSR_HIGH_PARALLEL=0`` to cap at 12).
    Forced OFF on the NVIDIA free tier -- 24-30 concurrent calls trigger the 429 storm."""
    if env_optimized_disabled():
        return False
    if _freetier_active():
        return False
    return not _falsy(os.environ.get("CSR_HIGH_PARALLEL", "1"))


def table_worker_cap() -> int:
    # On the NVIDIA free tier, never exceed the free-tier-safe table-worker count (default 6),
    # regardless of the optimized/high-parallel settings -- this is the hard ceiling that keeps a
    # direct caller (one that skips apply_build_env) from re-opening the 429 storm.
    if _freetier_active():
        try:
            return max(1, min(6, int(os.environ.get("CSR_TABLE_WORKERS", "6") or "6")))
        except ValueError:
            return 6
    try:
        lo = int(os.environ.get("CSR_TABLE_WORKERS_MIN", "24"))
        hi = int(os.environ.get("CSR_TABLE_WORKERS_MAX", "30"))
    except ValueError:
        lo, hi = 24, 30
    cpu = os.cpu_count() or 8
    if high_parallel_enabled():
        return min(hi, max(lo, cpu * 2))
    return min(12, max(8, cpu))


def apply_parallel_workers() -> None:
    """Set worker env for the current build tier."""
    # Free tier: pin safe caps and do NOT bump anything to 24-30 (or figure workers to 8-10).
    if apply_freetier_caps():
        return
    tw = table_worker_cap()
    try:
        cur = int(os.environ.get("CSR_TABLE_WORKERS", "0") or "0")
    except ValueError:
        cur = 0
    if cur < tw:
        os.environ["CSR_TABLE_WORKERS"] = str(tw)

    def _bump(name: str, lo: int, hi: int) -> None:
        target = max(lo, min(hi, os.cpu_count() or 8))
        try:
            cur_w = int(os.environ.get(name, "0") or "0")
        except ValueError:
            cur_w = 0
        if cur_w < target:
            os.environ[name] = str(target)

    _bump("CSR_FIGURE_WORKERS", 8, 10)
    os.environ.setdefault("CSR_BUNDLE_WORKERS", "3")
    os.environ.setdefault("CSR_TLF_INSERT_BATCH", "3")
    os.environ.setdefault("CSR_LLM_CONCURRENCY", os.environ.get("CSR_TABLE_WORKERS", str(tw)))


def apply_optimized_env() -> None:
    """Full-quality CSR build with higher parallelism (target ~20–30 min vs ~90 min serial)."""
    os.environ.setdefault("CSR_EARLY_TLF_PLACEMENT", "1")
    os.environ.setdefault("CSR_EXPORT_PDF", "0")
    os.environ["CSR_OPTIMIZED_BUILD"] = "1"
    ensure_full_quality_steps()
    apply_parallel_workers()


def apply_build_env(*, session=None, fast: bool | None = None, optimized: bool | None = None) -> str:
    """Apply env for the current build. Returns mode: ``fast``, ``optimized``, or ``standard``."""
    try:
        import csr_phase37_bridge as _p37

        _p37.install_llm_hooks()
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_speed")
    # Normalize free-tier caps up front so EVERY downstream default (incl. csr_assembly's
    # CSR_TABLE_WORKERS fallback of 24, read during standard-mode assembly) sees safe values.
    apply_freetier_caps()
    if fast is None:
        fast = is_fast_build(session)
    if optimized is None:
        optimized = is_optimized_build(session) if not fast else False
    os.environ.setdefault("CSR_EARLY_TLF_PLACEMENT", "1")
    os.environ.setdefault("CSR_EXPORT_PDF", "0")
    if fast:
        apply_speed_env(session=session, fast=True)
        return "fast"
    ensure_full_quality_steps()
    if optimized:
        apply_optimized_env()
        return "optimized"
    # Only clear a leftover "1" from a prior optimized run. Preserve an explicit
    # CSR_OPTIMIZED_BUILD=0 (the user opted OUT of high parallelism, e.g. to stay within a
    # free-tier rate limit) so repeated apply_build_env calls in one build don't silently flip
    # the mode back to optimized and re-bump the workers to 12-30.
    if _truthy(os.environ.get("CSR_OPTIMIZED_BUILD", "")):
        os.environ.pop("CSR_OPTIMIZED_BUILD", None)
    return "standard"


def apply_speed_env(*, session=None, fast: bool | None = None) -> bool:
    """Apply process env for the current build. Returns whether fast mode is active."""
    if fast is None:
        fast = is_fast_build(session)
    os.environ.setdefault("CSR_EARLY_TLF_PLACEMENT", "1")
    os.environ.setdefault("CSR_EXPORT_PDF", "0")
    if fast:
        os.environ["CSR_FAST_BUILD"] = "1"
        os.environ["CSR_SKIP_TABLE_SUMMARY"] = "1"
        os.environ["CSR_SKIP_ROUTER_LLM"] = "1"
        os.environ["CSR_EXPLAIN_FIGURES"] = "0"
        os.environ.setdefault("CSR_USE_LLM", "0")
        try:
            w = max(4, int(os.environ.get("CSR_TABLE_WORKERS", "6")))
        except ValueError:
            w = 6
        os.environ["CSR_TABLE_WORKERS"] = str(w)
        try:
            fw = max(2, int(os.environ.get("CSR_FIGURE_WORKERS", "6")))
        except ValueError:
            fw = 6
        os.environ.setdefault("CSR_FIGURE_WORKERS", str(fw))
        os.environ.setdefault("CSR_BUNDLE_WORKERS", "3")
        # Batch Word COM inserts (2–3 is usually safe; raise only if Word misbehaves).
        os.environ.setdefault("CSR_TLF_INSERT_BATCH", "2")
    else:
        ensure_full_quality_steps()
    return fast


def run_bundle_tasks(tasks: list[tuple[str, Callable[[], dict]]]) -> dict:
    """Run independent section-bundle builders (§9 / §12 / §11.5) in parallel when enabled."""
    if not tasks:
        return {}
    workers = bundle_workers()
    if workers <= 1 or len(tasks) == 1:
        out: dict = {}
        for _label, fn in tasks:
            try:
                out.update(fn() or {})
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_speed")
        return out
    out = {}
    with ThreadPoolExecutor(max_workers=min(workers, len(tasks))) as ex:
        futs = {ex.submit(fn): label for label, fn in tasks}
        for fut in as_completed(futs):
            try:
                out.update(fut.result() or {})
            except Exception as _csr_exc:
                swallow(_csr_exc, "csr_speed")
    return out


def optimized_build_caption() -> str:
    bits = ["full quality", "24–30 table workers" if high_parallel_enabled() else "parallel"]
    tw = os.environ.get("CSR_TABLE_WORKERS", "")
    fw = os.environ.get("CSR_FIGURE_WORKERS", "")
    if tw:
        bits.append(f"{tw} table workers")
    if fw:
        bits.append(f"{fw} figure workers")
    bw = os.environ.get("CSR_BUNDLE_WORKERS", "")
    if bw and bw != "1":
        bits.append(f"{bw} bundle workers")
    batch = os.environ.get("CSR_TLF_INSERT_BATCH", "")
    if batch and batch != "1":
        bits.append(f"Word TLF batch={batch}")
    return ", ".join(bits)


def fast_build_caption() -> str:
    bits = []
    if is_optimized_build():
        return optimized_build_caption()
    if skip_table_summary():
        bits.append("table captions only")
    if skip_router_llm():
        bits.append("deterministic TLF routing")
    if os.environ.get("CSR_EXPLAIN_FIGURES", "1").strip().lower() in ("0", "false", "no", "off"):
        bits.append("no figure narratives")
    tw = os.environ.get("CSR_TABLE_WORKERS", "")
    if tw:
        bits.append(f"{tw} table workers")
    batch = os.environ.get("CSR_TLF_INSERT_BATCH", "")
    if batch and batch != "1":
        bits.append(f"Word TLF batch={batch}")
    return ", ".join(bits) if bits else "standard quality build"