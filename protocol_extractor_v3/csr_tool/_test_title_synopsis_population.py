"""Test §1 title page + §2 synopsis LLM population (Deucrictibant protocol)."""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

SRC = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf"
)
REF = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
    r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_CSR_20261113_133744_1.pdf"
)
OUT = Path(__file__).parent / "_title_synopsis_test.json"

import os  # noqa: E402

import csr_builder  # noqa: E402
import csr_synopsis  # noqa: E402
from pip_bridge import extract_pdf  # noqa: E402


def _val(page, key: str) -> str:
    cv = page.get(key)
    return (cv.value or "").strip() if cv else ""


def _src(page, key: str) -> str:
    cv = page.get(key)
    return getattr(cv, "source", "") or "" if cv else ""


def _ref_snippets() -> dict[str, str]:
    """Light scrape of reference CSR §1/§2 for sanity checks."""
    try:
        import fitz
    except ImportError:
        return {}
    if not REF.is_file():
        return {}
    doc = fitz.open(REF)
    text = ""
    for i in range(min(8, len(doc))):
        text += doc[i].get_text() + "\n"
    doc.close()
    proto = ""
    m = re.search(r"PHA\d{6}-C\d{3}", text)
    if m:
        proto = m.group(0)
    drug = "deucrictibant" if re.search(r"deucrictibant", text, re.I) else ""
    sponsor = ""
    if re.search(r"Pharvaris", text, re.I):
        sponsor = "Pharvaris"
    return {"ref_protocol": proto, "ref_has_drug": drug, "ref_sponsor_hint": sponsor}


def main() -> int:
    t0 = time.time()
    print("extract…", flush=True)
    result = extract_pdf(SRC.read_bytes(), SRC.name, None)

    print("§1 title (use_llm=True)…", flush=True)
    t1 = time.time()
    page = csr_builder.build_csr_title_page(result, use_llm=True)
    t_title = time.time() - t1

    print("§2 synopsis (use_llm=True)…", flush=True)
    t2 = time.time()
    syn = csr_synopsis.build_csr_synopsis(result, title_page=page, sap_result=None, use_llm=True)
    t_syn = time.time() - t2

    checks: list[dict] = []

    def chk(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"check": name, "ok": ok, "detail": detail})
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] {name}" + (f" — {detail}" if detail else ""), flush=True)

    proto = _val(page, "protocol")
    chk("title_llm_used", page.llm_used, f"llm_used={page.llm_used}")
    chk(
        "protocol_number",
        bool(re.search(r"PHA022121-C306", proto, re.I)),
        proto[:120],
    )
    title = _val(page, "study_title")
    chk("study_title_nonempty", len(title) > 40, title[:100] + ("…" if len(title) > 100 else ""))
    chk(
        "test_drug_mentions_deucrictibant",
        bool(re.search(r"deucrictibant", _val(page, "test_drug"), re.I)),
        _val(page, "test_drug")[:80],
    )
    sponsors = _val(page, "sponsors")
    chk("sponsor_pharvaris", bool(re.search(r"pharvaris", sponsors, re.I)), sponsors[:80])
    phase = _val(page, "clinical_phase")
    chk("phase_3", "3" in phase, phase)

    if page.error:
        chk("title_page_no_error", False, page.error[:200])
    else:
        chk("title_page_no_error", True)

    # Synopsis: auto fields should be largely filled; manual fields may be empty.
    auto_filled = syn.filled_count
    chk("synopsis_auto_filled_min", auto_filled >= 10, f"filled_count={auto_filled}/{len(csr_synopsis.AUTO_FIELDS)}")
    meth = syn.get("methodology").value or ""
    chk("synopsis_methodology", len(meth.strip()) > 80, meth[:120] + "…")
    n_plan = syn.get("n_planned").value or ""
    chk("synopsis_n_planned", bool(re.search(r"\d", n_plan)), n_plan[:80])
    chk(
        "synopsis_protocol_aligns",
        "PHA022121" in (syn.get("title").value or "") or "deucrictibant" in (syn.get("title").value or "").lower(),
        (syn.get("title").value or "")[:100],
    )

    llm_syn = [
        k
        for k in csr_synopsis.AUTO_FIELDS
        if "ai" in (syn.get(k).note or "").lower() or "model" in (syn.get(k).note or "").lower()
    ]
    chk("synopsis_has_model_notes", len(llm_syn) >= 1 or auto_filled >= 12, f"model_fields={llm_syn[:6]}")

    title_fields = {
        k: {"value": _val(page, k), "source": _src(page, k), "filled": page.get(k).filled}
        for k in csr_builder.PROTOCOL_FIELDS
    }
    syn_fields = {}
    for k, label in csr_synopsis.SYNOPSIS_FIELDS.items():
        f = syn.get(k)
        val = (f.value or "").strip() if f else ""
        syn_fields[k] = {
            "label": label,
            "filled": bool(val),
            "manual": k in csr_synopsis.MANUAL_FIELDS,
            "source": getattr(f, "source", ""),
            "note": (getattr(f, "note", "") or "")[:200],
            "preview": val[:300] + ("…" if len(val) > 300 else ""),
        }

    report = {
        "env": {
            "CSR_LLM_PROVIDER": os.getenv("CSR_LLM_PROVIDER"),
            "CSR_LLM_ROUTING": os.getenv("CSR_LLM_ROUTING"),
            "OLLAMA_MODEL": os.getenv("OLLAMA_MODEL"),
            "CSR_TEXT_MODEL": os.getenv("CSR_TEXT_MODEL"),
            "CSR_SYNOPSIS_VERBATIM": os.getenv("CSR_SYNOPSIS_VERBATIM"),
        },
        "timings_sec": {"title": round(t_title, 1), "synopsis": round(t_syn, 1), "total": round(time.time() - t0, 1)},
        "title_page": {
            "llm_used": page.llm_used,
            "error": page.error,
            "filled_count": page.filled_count,
            "cover_date": page.cover_date,
            "fields": title_fields,
        },
        "synopsis": {"filled_count": auto_filled, "fields": syn_fields},
        "reference_hints": _ref_snippets(),
        "checks": checks,
        "all_passed": all(c["ok"] for c in checks),
    }
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nWrote {OUT}")
    print(f"ALL_PASS={report['all_passed']}  ({auto_filled} synopsis auto fields, title filled {page.filled_count})")
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())