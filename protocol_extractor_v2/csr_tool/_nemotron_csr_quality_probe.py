"""Probe Nemotron: summaries, footnotes in render, DOCX alignment vs reference."""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv

load_dotenv(ROOT.parent / ".env")
load_dotenv(ROOT / ".env")

os.environ["CSR_LLM_PROVIDER"] = "nvidia"
os.environ["CSR_LLM_ROUTING"] = "hosted"
os.environ["CSR_TEXT_MODEL"] = ""
os.environ["OLLAMA_VISION_MODEL"] = ""
os.environ.setdefault("NVIDIA_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b")
os.environ["CSR_CLAUDE_REVIEW"] = "0"

REF_PDF = Path(
    r"C:\Users\aashish\Downloads\A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744.pdf"
)
CUR_DOCX = Path(
    r"C:\Users\aashish\Downloads\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cro_CSR_20261125_124549.docx"
)

SAMPLE_TABLE_MD = """| Group | N | Event rate |
|-------|---|------------|
| Deucrictibant | 20 | 8 (40.0%) |
| Placebo | 20 | 12 (60.0%) |
"""
SAMPLE_FOOTNOTE = (
    "Percentages are based on the safety analysis set. "
    "AE = adverse event; TEAE = treatment-emergent adverse event."
)


def _esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;")


def test_footnote_render() -> bool:
    import csr_tlf_render_v4 as v4

    item = SimpleNamespace(
        name="Table 2:",
        markdown=SAMPLE_TABLE_MD,
        summary="This table presents attack rates by treatment group in the safety set (N=40).",
        footnote=SAMPLE_FOOTNOTE,
        formal_caption="",
        section="12.2",
        section_name="Adverse Events",
    )
    html = v4.render_table_block_v4(item, grid_html=lambda md: "<table/>", esc=_esc, tag_home=False)
    ok_fn = "Table footnotes:" in html and "TEAE" in html
    ok_summ = "safety set" in html.lower()
    ok_no_dup = html.count("Table 2:") == 1
    return ok_fn and ok_summ and ok_no_dup


def test_dedup_placement() -> bool:
    import csr_tlf_render_v4 as v4

    a = SimpleNamespace(
        evidence_id="T-4",
        name="Table 2:",
        markdown="|x|",
        summary="s1",
        footnote="fn",
    )
    b = SimpleNamespace(
        evidence_id="T-4",
        name="Table 2:",
        markdown="|x|",
        summary="s2",
        footnote="fn",
    )
    kept, dropped = v4.unique_for_location([a, b])
    return len(kept) == 1 and len(dropped) == 1


def test_nemotron_table_summary() -> tuple[bool, str, float]:
    import pip_bridge  # noqa: F401

    import csr_assembly as asm

    t0 = time.time()
    summary = asm.summarize_table(
        "Table 2: Adverse events (safety analysis set)",
        SAMPLE_TABLE_MD,
        footnote=SAMPLE_FOOTNOTE,
    )
    dt = time.time() - t0
    words = len((summary or "").split())
    ok = words >= 40 and "40" in (summary or "")
    return ok, (summary or "")[:400], dt


def audit_docx(path: Path) -> dict:
    from docx import Document

    if not path.is_file():
        return {"exists": False}
    d = Document(str(path))
    text = "\n".join((p.text or "") for p in d.paragraphs)
    tbl_caps = re.findall(r"(?im)^\s*Table\s+[\w.]+:?", text)
    fig_caps = re.findall(r"(?im)^\s*Figure\s+[\w.]+", text)
    fn_hits = text.lower().count("table footnotes")
    summ_kw = len(re.findall(r"(?i)\b(presents|summar(y|ies)|analysis set)\b", text))
    bad89 = text.lower().count("table 89")
    bad_prot = len(re.findall(r"(?i)table\s+(8[0-9]|9[0-9])\b", text))
    return {
        "exists": True,
        "paras": len(d.paragraphs),
        "tables": len(d.tables),
        "table_caption_lines": len(tbl_caps),
        "figure_caption_lines": len(fig_caps),
        "table_footnotes_labels": fn_hits,
        "summary_like_phrases": summ_kw,
        "table_89_mentions": bad89,
        "protocol_high_table_nums": bad_prot,
        "chars": len(text),
    }


def main() -> int:
    import pip_bridge  # noqa: F401
    from pip_bridge import population_llm_status, provider_info

    print("=== Route ===")
    print("CSR_LLM_ROUTE_STATUS:", os.environ.get("CSR_LLM_ROUTE_STATUS"))
    ok, detail = population_llm_status()
    print("population_llm_status:", ok, detail)
    print("provider:", json.dumps(provider_info(), indent=2))

    print("\n=== Unit: footnote HTML + dedup ===")
    fn_ok = test_footnote_render()
    dedup_ok = test_dedup_placement()
    print(f"[{'PASS' if fn_ok else 'FAIL'}] footnotes in v4.1 HTML block")
    print(f"[{'PASS' if dedup_ok else 'FAIL'}] duplicate table id dropped")

    print("\n=== Nemotron: live table summary ===")
    try:
        sum_ok, excerpt, dt = test_nemotron_table_summary()
        print(f"[{'PASS' if sum_ok else 'FAIL'}] summary ({dt:.1f}s, {len(excerpt.split())} words shown)")
        print("excerpt:", excerpt.replace("\n", " ")[:350])
    except Exception as e:
        print(f"[FAIL] summarize_table: {type(e).__name__}: {e}")
        sum_ok = False

    print("\n=== DOCX alignment audit (current export) ===")
    cur = audit_docx(CUR_DOCX)
    print("current:", json.dumps(cur, indent=2))
    align_ok = (
        cur.get("exists")
        and cur.get("table_89_mentions", 99) <= 2
        and cur.get("protocol_high_table_nums", 99) <= 5
        and cur.get("table_footnotes_labels", 0) >= 3
    )
    print(f"[{'PASS' if align_ok else 'WARN/FAIL'}] alignment vs prior complaints (Table 89 dup, footnotes)")

    print("\n=== Expected TLF package (registry) ===")
    reg = ROOT / "phase_csr_completeness" / "TABLE_FIGURE_REGISTRY.csv"
    if reg.is_file():
        lines = reg.read_text(encoding="utf-8").splitlines()
        tlf_tables = sum(1 for ln in lines[1:] if ln.strip() and "Tables_and_figures" in ln)
        print(f"registry rows (TLF): {tlf_tables} (full build should summarize each routed table)")

    print("\n=== Verdict ===")
    live_ok = fn_ok and dedup_ok and sum_ok
    print(
        "Nemotron CAN produce summaries + footnotes render OK;"
        if live_ok
        else "Live Nemotron summary or unit checks FAILED;"
    )
    print(
        "Current DOCX still reflects OLD local build — re-export with run_v2_nvidia.cmd to verify end-to-end."
        if not align_ok
        else "Current DOCX passes alignment smoke checks."
    )
    return 0 if live_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())