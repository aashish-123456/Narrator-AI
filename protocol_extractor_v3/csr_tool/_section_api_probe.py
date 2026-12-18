"""API + per-section build probe (NVIDIA Nemotron path).

Exercises the same code paths as Step 1 / export:
  - integrate.api.nvidia.com JSON gateway
  - build_csr_title_page (§1, §7–§10 narratives, §9/§11/§12 lifts)
  - synopsis verbatim export HTML
  - §5/§6 seeds, §8 objectives, §9 SoA, TLF collect + one summarize_table API call
  - csr_section_validation register

Writes: csr_tool/_section_api_probe_result.json
        csr_tool/_section_api_probe_report.md
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
import traceback
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
ATT = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
)
PROTO = ATT / "A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf"
TLF = ATT / "Tables_and_figures.pdf"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "pip-platform" / "apps" / "api"))

load_dotenv(ROOT.parent / ".env")
load_dotenv(ROOT / ".env")

os.environ.setdefault("CSR_LLM_PROVIDER", "nvidia")
os.environ.setdefault("CSR_LLM_ROUTING", "hosted")
os.environ.setdefault("NVIDIA_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b")
os.environ["CSR_TEXT_MODEL"] = ""
os.environ["OLLAMA_VISION_MODEL"] = ""
os.environ.setdefault("CSR_SYNOPSIS_VERBATIM", "1")
os.environ.setdefault("CSR_SYNOPSIS_VERBATIM_TABLE", "1")
os.environ.setdefault("CSR_SYNOPSIS_TABLE1_BACKFILL", "0")
os.environ.setdefault("CSR_SYNOPSIS_TABLE2_MODE", "template")

SAMPLE_MD = "| Group | N | % |\n|---|---|---|\n| Deucrictibant | 20 | 50% |\n| Placebo | 20 | 50% |\n"


def _record(out: list, name: str, ok: bool, sec: float, detail: str, preview: str = "",
            api: bool = False) -> None:
    out.append({
        "section": name,
        "ok": ok,
        "api_call": api,
        "seconds": round(sec, 2),
        "detail": detail,
        "preview": (preview or "")[:600],
    })


def _preview(val, n: int = 160) -> str:
    if val is None:
        return ""
    if hasattr(val, "value"):
        s = (getattr(val, "value", "") or "").strip()
    elif isinstance(val, dict):
        s = json.dumps(val, default=str)[:n]
    elif isinstance(val, list):
        s = f"[{len(val)} items]"
    else:
        s = str(val).strip()
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


async def _test_gateway_json() -> tuple[bool, str, float]:
    from pip_bridge import _REAL_JSON, _text_gateway

    model = os.environ.get("OLLAMA_MODEL") or os.environ.get("NVIDIA_MODEL", "")
    gw = _text_gateway(model)
    t0 = time.time()
    res = await _REAL_JSON(
        gw,
        system="Reply with one JSON object only.",
        prompt='Return exactly: {"section_probe": true, "route": "nvidia"}',
        max_tokens=128,
    )
    dt = time.time() - t0
    data = getattr(res, "data", None)
    ok = isinstance(data, dict) and data.get("section_probe") is True
    return ok, repr(data)[:240], dt


def _section_checks_from_page(page, results: list) -> None:
    """Deterministic + LLM-filled fields on CSRTitlePage after build_csr_title_page."""
    import csr_builder as B

    checks = [
        ("§1", "study_title", page.get("study_title"), lambda v: len(_preview(v)) > 30),
        ("§1", "sponsors", page.get("sponsors"), lambda v: bool(_preview(v))),
        ("§1", "protocol", page.get("protocol"), lambda v: "PHA" in _preview(v)),
        ("§7", "introduction", page.introduction, lambda v: len(_preview(v)) > 80),
        ("§7", "introduction_source", None, None),
        ("§7.1", "therapeutic_area", page.get("therapeutic_area"), lambda v: (
            len(_preview(v)) > 80
            or len((getattr(page, "introduction_source", "") or "")) > 500
        )),
        ("§8", "objectives (via page)", None, None),  # filled separately
        ("§9.1", "study_design", page.study_design, lambda v: len(_preview(v)) > 40),
        ("§9.1.1", "study_timing", page.study_timing, lambda v: len(_preview(v)) > 20),
        ("§9.3", "inclusion", page.inclusion, lambda v: len(_preview(v)) > 40),
        ("§9.3", "exclusion", page.exclusion, lambda v: len(_preview(v)) > 20),
        ("§9.4", "treatments", page.treatments, lambda v: bool(v)),
        ("§10", "study_population_10", page.study_population_10, lambda v: bool(v)),
        ("§11", "section11", page.section11, lambda v: bool(v)),
        ("§12", "section12_evidence", page.section12_evidence, lambda v: bool(v)),
        ("§12.5", "section12_labs", page.section12_labs, lambda v: v is not None),
        ("§9.5", "section95", page.section95, lambda v: bool(v)),
    ]
    for sec, label, val, pred in checks:
        if label.startswith("objectives"):
            continue
        t0 = time.time()
        try:
            ok = pred(val) if pred else bool(val)
            _record(results, f"{sec} {label}", ok, time.time() - t0,
                    "POPULATED" if ok else "EMPTY/SHORT",
                    _preview(val), api=sec == "§1")
        except Exception as e:
            _record(results, f"{sec} {label}", False, 0, str(e), api=False)


def main() -> int:
    import pip_bridge  # noqa: F401
    from pip_bridge import extract_pdf, population_llm_status, provider_info

    fast = os.environ.get("CSR_SECTION_PROBE_FAST", "").strip().lower() in ("1", "true", "yes")

    results: list[dict] = []
    t_all = time.time()

    ok_route, route_detail = population_llm_status()
    meta = {
        "CSR_LLM_ROUTE_STATUS": os.environ.get("CSR_LLM_ROUTE_STATUS"),
        "OLLAMA_BASE_URL": os.environ.get("OLLAMA_BASE_URL"),
        "OLLAMA_MODEL": os.environ.get("OLLAMA_MODEL"),
        "NVIDIA_MODEL": os.environ.get("NVIDIA_MODEL"),
        "population_llm_ok": ok_route,
        "population_llm_detail": route_detail,
        "provider": provider_info(),
        "probe_mode": "fast" if fast else "full",
        "protocol": str(PROTO),
        "tlf": str(TLF) if TLF.is_file() else None,
    }

    try:
        ok, detail, sec = asyncio.run(_test_gateway_json())
        _record(results, "API NVIDIA gateway JSON", ok, sec, detail, api=True)
    except Exception as e:
        _record(results, "API NVIDIA gateway JSON", False, 0, f"{type(e).__name__}: {e}", api=True)

    if not PROTO.is_file():
        _record(results, "Intake", False, 0, f"Missing protocol: {PROTO}")
        _write_report(meta, results, t_all)
        return 1

    t0 = time.time()
    proto_res = extract_pdf(PROTO.read_bytes(), PROTO.name, None)
    _record(results, "Intake extract_pdf", proto_res is not None, time.time() - t0,
            f"pages={getattr(proto_res, 'page_count', '?')}", api=False)

    import csr_builder
    import csr_synopsis
    import csr_assembly as asm
    import csr_export as ce
    import csr_sections_56 as s56
    import csr_section_validation as vld

    page = None
    syn = None
    obj_md = ""
    soa_md = ""
    subs5 = None
    tlf_items: list = []

    # --- Single Nemotron-heavy build_csr_title_page (feeds §1, §7–§12) ---
    try:
        t0 = time.time()
        page = csr_builder.build_csr_title_page(proto_res, use_llm=not fast)
        sec = time.time() - t0
        ok = page.filled_count >= 5 and (fast or getattr(page, "llm_used", False))
        _record(results, "API build_csr_title_page (§1+§7–§12)", ok, sec,
                f"mode={'fast' if fast else 'full'} filled={page.filled_count} "
                f"llm_used={getattr(page, 'llm_used', False)} "
                f"err={getattr(page, 'error', '')[:120]}",
                _preview(page.get("study_title")), api=True)
        _section_checks_from_page(page, results)
        ok = (
            page.filled_count >= (4 if fast else 5)
            and page.get("protocol").filled
            and page.get("sponsors").filled
            and (fast or getattr(page, "llm_used", False))
        )
        _record(results, "API build_csr_title_page (§1+§7–§12)", ok, sec,
                f"mode={'fast' if fast else 'full'} filled={page.filled_count} "
                f"llm_used={getattr(page, 'llm_used', False)} "
                f"err={getattr(page, 'error', '')[:120]}",
                _preview(page.get("study_title")), api=True)
        _section_checks_from_page(page, results)
    except Exception as e:
        _record(results, "API build_csr_title_page (§1+§7–§12)", False, 0,
                traceback.format_exc()[-500:], api=True)

    try:
        t0 = time.time()
        syn = csr_synopsis.build_csr_synopsis(proto_res, title_page=page, use_llm=False)
        sec = time.time() - t0
        t1_rows = ce._synopsis_rows_from_syn(syn)
        t2_rows = ce._synopsis_table2_rows_for_fill(syn)
        html1 = ce._synopsis_verbatim_html(syn)
        html2 = ce._synopsis_table2_html(syn)
        ok = (
            len(t1_rows) >= 10
            and html1
            and len(t2_rows) >= 2
            and html2
            and "Study Endpoints" in (syn.verbatim_table2_region or "")
            and "endpoint" in " ".join(lab.lower() for lab, _ in t2_rows)
        )
        _record(results, "§2 Synopsis export HTML", ok, sec,
                f"t1_rows={len(t1_rows)} t2_rows={len(t2_rows)} "
                f"region={len(syn.verbatim_region or '')}", api=False)
    except Exception as e:
        _record(results, "§2 Synopsis export HTML", False, 0, str(e))

    try:
        t0 = time.time()
        obj = asm.objectives_content(proto_res)
        obj_md = getattr(obj, "markdown", None) or str(obj or "")
        sec = time.time() - t0
        ok = len(obj_md.strip()) > 80
        _record(results, "§8 Objectives", ok, sec, f"chars={len(obj_md)}", _preview(obj_md), api=False)
    except Exception as e:
        _record(results, "§8 Objectives", False, 0, str(e))

    try:
        t0 = time.time()
        soa = asm.schedule_of_assessments(proto_res)
        soa_md = getattr(soa, "markdown", None) or str(soa or "")
        sec = time.time() - t0
        ok = len(soa_md.strip()) > 40
        _record(results, "§9.1 SoA", ok, sec, f"chars={len(soa_md)}", _preview(soa_md), api=False)
    except Exception as e:
        _record(results, "§9.1 SoA", False, 0, str(e))

    try:
        t0 = time.time()
        abbr = asm.abbreviations_table([proto_res], use_llm=False)
        teae = next((r for r in abbr if r[0].upper() == "TEAE"), None)
        bad = [r for r in abbr if " " in r[0] and "(" in r[0]]
        sec = time.time() - t0
        ok = len(abbr) >= 5 and teae and teae[1] and not bad
        _record(results, "§4 Abbreviations", ok, sec,
                f"count={len(abbr)} teae_col_ok={bool(teae and teae[1])} bad_keys={len(bad)}",
                f"{teae[0]} | {teae[1]}" if teae else "", api=False)
    except Exception as e:
        _record(results, "§4 Abbreviations", False, 0, str(e))

    try:
        t0 = time.time()
        subs5 = s56.extract_section5_subs(proto_res, page, use_llm=False)
        pers6 = s56.extract_section6_personnel(page, proto_res) if page else {}
        sec = time.time() - t0
        ok = len(subs5 or []) >= 3
        _record(results, "§5 Ethics subs", ok, sec, f"subs={len(subs5 or [])}", api=False)
        _record(results, "§6 Personnel", len(pers6) >= 1, 0,
            tlf_res = extract_pdf(TLF.read_bytes(), TLF.name, None)
            items, dropped = asm.collect_tlf_items([("tlf", tlf_res), ("protocol", proto_res)])
            tlf_items = items
            sec = time.time() - t0
            _record(results, "§10–§14 TLF collect", len(items) > 0, sec,
                    f"tables={len(items)} dropped={dropped}", api=False)
        except Exception as e:
            _record(results, "§10–§14 TLF collect", False, 0, str(e))

    try:
        t0 = time.time()
        summary = asm.summarize_table(
            "Table S-1: Demographics (safety analysis set)",
            SAMPLE_MD,
            footnote="TEAE = treatment-emergent adverse event.",
        )
        sec = time.time() - t0
        words = len((summary or "").split())
        ok = words >= 25
        _record(results, "API summarize_table (TLF)", ok, sec, f"words={words}", summary or "", api=True)
    except Exception as e:
        _record(results, "API summarize_table (TLF)", False, 0,
                f"{type(e).__name__}: {e}", api=True)

    try:
        t0 = time.time()
        report = vld.validate_content_build(
            page, tlf_items=tlf_items, objectives=obj_md,
            synopsis=syn, sec5_subs=subs5,
            study_label="PHA022121-C306",
        )
        sec = time.time() - t0
        counts = report.summary.get("status_counts") or {}
        populated = counts.get("POPULATED", 0)
        ok = populated >= 15
        _record(results, "Section validation register", ok, sec,
                json.dumps(counts), vld.format_report_md(report)[:400], api=False)
    except Exception as e:
        _record(results, "Section validation register", False, 0, str(e))

    return _write_report(meta, results, t_all)


def _write_report(meta: dict, results: list, t_all: float) -> int:
    payload = {
        "meta": meta,
        "results": results,
        "api_calls": sum(1 for r in results if r.get("api_call")),
        "passed": sum(1 for r in results if r["ok"]),
        "failed": sum(1 for r in results if not r["ok"]),
        "total_s": round(time.time() - t_all, 2),
    }
    json_path = ROOT / "csr_tool" / "_section_api_probe_result.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md_lines = [
        "# CSR section API probe",
        "",
        f"- Route: **{meta.get('CSR_LLM_ROUTE_STATUS')}** / `{meta.get('NVIDIA_MODEL')}`",
        f"- Passed: **{payload['passed']}/{len(results)}** in **{payload['total_s']}s**",
        f"- Live API checks: **{payload['api_calls']}**",
        "",
        "| Section | OK | API | sec | Detail |",
        "|---|:---:|:---:|---:|---|",
    ]
    for r in results:
        md_lines.append(
            f"| {r['section']} | {'✓' if r['ok'] else '✗'} | "
            f"{'yes' if r.get('api_call') else '—'} | {r['seconds']} | {r['detail'][:120]} |")
    md_path = ROOT / "csr_tool" / "_section_api_probe_report.md"
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    print("=== CSR section API probe ===")
    for r in results:
        tag = "PASS" if r["ok"] else "FAIL"
        api = " [API]" if r.get("api_call") else ""
        print(f"[{tag}]{api} {r['section']} ({r['seconds']}s) — {r['detail'][:160]}")
    print(f"\n{payload['passed']}/{len(results)} passed — wrote {json_path.name} + {md_path.name}")
    return 0 if payload["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())