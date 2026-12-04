"""Audit §2 synopsis + §4 abbreviations for RAPIDe-3 protocol."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PROTO = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments"
    r"\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_1.pdf"
)
OUT = Path(__file__).parent


def protocol_synopsis_snippet() -> str:
    import fitz

    doc = fitz.open(PROTO)
    buf: list[str] = []
    in_syn = False
    for i in range(min(25, doc.page_count)):
        text = doc[i].get_text("text") or ""
        if re.search(r"(?im)^\s*synopsis\s*$", text):
            in_syn = True
        if in_syn:
            buf.append(f"--- pdf page {i + 1} ---\n{text}")
        if in_syn and i > 0 and re.search(r"(?im)^\s*table of contents\s*$", text):
            break
    doc.close()
    return "\n".join(buf)


def main() -> None:
    import csr_assembly
    import csr_builder
    import csr_synopsis
    import pip_bridge

    raw = PROTO.read_bytes()
    result = pip_bridge.extract_pdf(raw, PROTO.name)

    report: dict = {"protocol_pdf": str(PROTO), "checks": []}

    def add_check(name: str, ok: bool, detail: str):
        report["checks"].append({"name": name, "ok": ok, "detail": detail})

    proto_snip = protocol_synopsis_snippet()
    (OUT / "PROTOCOL_SYNOPSIS_SNIPPET.txt").write_text(proto_snip[:12000], encoding="utf-8")

    for use_llm in (False, True):
        page = csr_builder.build_csr_title_page(result, use_llm=use_llm)
        syn = csr_synopsis.build_csr_synopsis(
            result, title_page=page, sap_result=None, use_llm=use_llm)
        key = "llm_off" if not use_llm else "llm_on"
        fields_out = {}
        for label, parts in csr_synopsis.SYNOPSIS_ROWS:
            for fk, sub in parts:
                c = syn.get(fk)
                fields_out[fk] = {
                    "ich_row": label,
                    "sub_label": sub,
                    "filled": c.filled,
                    "source": c.source,
                    "note": c.note,
                    "value": c.value,
                }
        report[key] = {
            "filled_count": syn.filled_count,
            "auto_fields": len(csr_synopsis.AUTO_FIELDS),
            "fields": fields_out,
        }

    on = report["llm_on"]["fields"]
    off = report["llm_off"]["fields"]

    # Correctness heuristics vs protocol expectations
    ing = on.get("active_ingredient", {}).get("value", "")
    add_check(
        "active_ingredient",
        "deucrictibant" in ing.lower(),
        f"value={ing[:80]!r}",
    )

    tp = on.get("test_product", {}).get("value", "")
    add_check(
        "test_product_not_endpoint_fragment",
        "pgi-c" not in tp.lower() and "little better" not in tp.lower(),
        f"value={tp[:120]!r}",
    )
    add_check(
        "test_product_has_dose_or_form",
        bool(re.search(r"(?i)oral|capsule|mg|deucrictibant", tp)),
        f"value={tp[:120]!r}",
    )

    inc = on.get("diagnosis_inclusion", {}).get("value", "")
    add_check(
        "inclusion_not_one_liner_only",
        len(inc) > 200 or "provision of written" in inc.lower(),
        f"len={len(inc)} preview={inc[:100]!r}...",
    )

    meth = on.get("methodology", {}).get("value", "")
    add_check(
        "methodology_not_truncated_mid_protocol",
        "protocol, version" not in meth[-80:].lower() if len(meth) > 100 else True,
        f"len={len(meth)} tail={meth[-100:]!r}",
    )

    stats = on.get("statistical_methods", {}).get("value", "")
    add_check(
        "statistical_methods_not_supplement_figure_list",
        not stats.strip().startswith("• Figure") and "Table S1" not in stats[:80],
        f"preview={stats[:150]!r}",
    )

    centres = on.get("study_centres", {}).get("value", "")
    add_check(
        "study_centres_not_ethics_only",
        "ethics committee" not in centres[:60].lower() or "multicentre" in centres.lower(),
        f"preview={centres[:120]!r}",
    )

    n_plan = on.get("n_planned", {}).get("value", "")
    add_check("n_planned_has_120", "120" in n_plan, f"value={n_plan!r}")

    abbr_llm = csr_assembly.abbreviations_table([result], use_llm=True)
    abbr_no = csr_assembly.abbreviations_table([result], use_llm=False)
    report["abbreviations"] = {
        "count_llm_on": len(abbr_llm),
        "count_llm_off": len(abbr_no),
        "doc_llm_on": sum(1 for r in abbr_llm if len(r) > 2 and r[2] == "doc"),
        "ai_llm_on": sum(1 for r in abbr_llm if len(r) > 2 and r[2] == "ai"),
    }

    bad_abbr = []
    for a, d, s in abbr_llm:
        if d == a or d == "FMABC" and a == "ABC":
            bad_abbr.append((a, d, s))
        if a == "AMRA" and "Modified" in d:
            bad_abbr.append((a, d, s))
    report["abbreviations"]["suspicious_rows"] = [
        {"abbr": a, "def": d, "source": s} for a, d, s in bad_abbr[:20]
    ]
    add_check(
        "abbreviations_no_abc_equals_fmabc",
        not any(a == "ABC" and d == "FMABC" for a, d, s in abbr_llm),
        str([(a, d) for a, d, s in abbr_llm if a in ("ABC", "FMABC")]),
    )

    amra = [(a, d, s) for a, d, s in abbr_llm if "AMRA" in a]
    report["abbreviations"]["amra_rows"] = [
        {"abbr": a, "def": d, "source": s} for a, d, s in amra
    ]

    out_json = OUT / "SYNOPSIS_ABBR_AUDIT.json"
    out_json.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    print("Synopsis LLM-on filled:", report["llm_on"]["filled_count"])
    print("Synopsis LLM-off filled:", report["llm_off"]["filled_count"])
    print()
    for c in report["checks"]:
        status = "PASS" if c["ok"] else "FAIL"
        print(f"  [{status}] {c['name']}: {c['detail'][:200]}")
    print()
    print("Abbreviations:", report["abbreviations"])
    print("Wrote", out_json)


if __name__ == "__main__":
    main()
