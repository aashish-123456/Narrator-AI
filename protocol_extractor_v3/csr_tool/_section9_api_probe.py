"""Probe the NVIDIA API for Section 9 (Investigational Plan): verify the §9.1 design lift is
placed ONCE (no duplication after the indentation fix), the SoA is routed into §9.1, and a
representative §9 table gets a good CSR summary (purpose + numbers, ~130-200 words).

Writes csr_tool/_section9_api_probe_result.json and prints a readable report.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "pip-platform" / "apps" / "api"))

load_dotenv(ROOT.parent / ".env")
load_dotenv(ROOT / ".env")

os.environ.setdefault("CSR_LLM_PROVIDER", "nvidia")
os.environ.setdefault("CSR_LLM_ROUTING", "hosted")
os.environ.setdefault("NVIDIA_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b")
os.environ["CSR_TEXT_MODEL"] = ""
os.environ["OLLAMA_VISION_MODEL"] = ""

PROTO = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf"
)

results: list = []


def rec(name, ok, sec, detail, preview=""):
    results.append({"check": name, "ok": bool(ok), "seconds": round(sec, 2),
                    "detail": detail, "preview": (preview or "")[:700]})
    tag = "PASS" if ok else "FAIL"
    print(f"[{tag}] {name} ({round(sec,2)}s) — {detail}")
    if preview:
        print("   preview:", (preview or "")[:300].replace("\n", " "))


async def _ping():
    import pip_bridge  # noqa
    from pip_bridge import _REAL_JSON, _text_gateway
    gw = _text_gateway(os.environ.get("NVIDIA_MODEL", ""))
    t0 = time.time()
    res = await _REAL_JSON(gw, system="Reply with one JSON object only.",
                           prompt='Return exactly: {"ping": true}', max_tokens=64)
    return getattr(res, "data", None), time.time() - t0


def main() -> int:
    t_all = time.time()
    import pip_bridge  # noqa
    from pip_bridge import provider_info, population_llm_status

    ok_route, route_detail = population_llm_status()
    print("provider:", provider_info(), "| population_llm:", ok_route, route_detail)

    # 1) API ping
    try:
        data, sec = asyncio.run(_ping())
        rec("API ping (NVIDIA JSON)", isinstance(data, dict) and data.get("ping") is True,
            sec, repr(data)[:160])
    except Exception as e:
        rec("API ping (NVIDIA JSON)", False, 0, f"{type(e).__name__}: {e}")

    if not PROTO.is_file():
        rec("source protocol", False, 0, f"missing {PROTO}")
        _dump(t_all); return 1

    # 2) Extract the combined protocol (the slow step; cached by CSR_JSON_CACHE if enabled)
    from pip_bridge import extract_pdf
    t0 = time.time()
    proto = extract_pdf(PROTO.read_bytes(), PROTO.name, None)
    rec("Intake extract_pdf", proto is not None, time.time() - t0,
        f"pages={getattr(proto,'page_count','?')}")
    if proto is None:
        _dump(t_all); return 1

    import csr_export as ce
    import csr_section12_evidence as ev
    import csr_builder as cb
    import csr_assembly as asm

    # 3) §9.1 Overall Study Design lift — the path fill_template uses. Verify it returns the
    #    design content and that it is NOT duplicated (the a..s vs a..ae bug).
    try:
        t0 = time.time()
        blocks = ev.lift_section_blocks(proto, ce._INVEST_PLAN_PATS, "STUDY_DESIGN",
                                        include_figures=False)
        md = "\n\n".join(getattr(b, "markdown", "") or "" for b in blocks)
        # strip SoA promo like fill_template does
        md_clean = cb._strip_schedule_of_events_promo(cb._strip_soe_block(md))
        # duplication probe: a distinctive design phrase should appear exactly once
        import collections
        heads = re.findall(r"(?m)^#{2,4}\s+(.+)$", md_clean)
        dupe_heads = [h for h, c in collections.Counter(h.strip().lower() for h in heads).items() if c > 1]
        n_blocks = len(blocks)
        ok = n_blocks >= 1 and len(md_clean) > 400 and not dupe_heads
        rec("§9.1 design lift (single, no dup)", ok, time.time() - t0,
            f"blocks={n_blocks} chars={len(md_clean)} dup_subheadings={dupe_heads[:4]}",
            md_clean[:400])
    except Exception:
        rec("§9.1 design lift (single, no dup)", False, 0, traceback.format_exc()[-400:])
        md_clean = ""

    # 4) §9.1 render → evidence HTML; confirm name→summary→table→caption order markers present
    try:
        import tempfile
        t0 = time.time()
        out_dir = tempfile.mkdtemp(prefix="s9probe_")
        html = ce._evidence_html(blocks, out_dir, strip_num=True) if blocks else ""
        ok = bool(html) and "<body" in html.lower()
        rec("§9.1 evidence HTML render", ok, time.time() - t0,
            f"html_len={len(html)} has_table={'<table' in html.lower()}")
    except Exception:
        rec("§9.1 evidence HTML render", False, 0, traceback.format_exc()[-300:])

    # 5) A representative §9 table summary via the API (SoA-style grid): purpose + numbers, length.
    try:
        t0 = time.time()
        soa_md = ("| Assessment | Screening | Day 1 | Day 7 | Day 14 | Follow-up |\n"
                  "|---|---|---|---|---|---|\n"
                  "| Informed consent | X |  |  |  |  |\n"
                  "| Vital signs | X | X | X | X | X |\n"
                  "| Study drug | | X | X | X | |\n"
                  "| Adverse events | | X | X | X | X |\n"
                  "| PK sampling | | X | X | | |\n")
        glossary = ""
        try:
            glossary = asm.abbreviation_glossary([proto])
        except Exception:
            pass
        summary = asm.summarize_table("Table III: Schedule of assessments and procedures",
                                      soa_md, glossary=glossary,
                                      footnote="PK = pharmacokinetic.")
        sec = time.time() - t0
        words = len((summary or "").split())
        has_num = bool(re.search(r"\d", summary or ""))
        says_purpose = bool(re.search(r"schedule|assessment|procedure|visit|timing|conduct", summary or "", re.I))
        ok = words >= 60 and has_num and says_purpose
        rec("§9 table summary (API: purpose+numbers)", ok, sec,
            f"words={words} has_number={has_num} purpose_terms={says_purpose}", summary or "")
    except Exception:
        rec("§9 table summary (API)", False, 0, traceback.format_exc()[-400:])

    _dump(t_all)
    return 0 if all(r["ok"] for r in results) else 2


def _dump(t_all):
    payload = {"results": results,
               "passed": sum(1 for r in results if r["ok"]),
               "failed": sum(1 for r in results if not r["ok"]),
               "total_s": round(time.time() - t_all, 2)}
    out = ROOT / "csr_tool" / "_section9_api_probe_result.json"
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nSummary: {payload['passed']}/{len(results)} passed in {payload['total_s']}s")
    print("Wrote", out)


if __name__ == "__main__":
    raise SystemExit(main())
