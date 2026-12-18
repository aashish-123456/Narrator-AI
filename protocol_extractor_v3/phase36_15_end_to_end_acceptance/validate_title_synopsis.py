"""Validate §1 protocol number and §2 synopsis fields from protocol PDF."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PROTO = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments"
    r"\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_2.pdf"
)
OUT = Path(__file__).parent / "SYNOPSIS_TITLE_VALIDATION.json"


def main() -> None:
    import pip_bridge
    import csr_builder
    import csr_synopsis
    import study_package_gate as spg
    import study_context as sc

    raw = PROTO.read_bytes()
    cleaned, strip_rep = spg.strip_superseded_protocol_versions(raw)
    vers = spg.list_protocol_versions(raw)
    result = pip_bridge.extract_pdf(cleaned, PROTO.name)

    page = csr_builder.build_csr_title_page(result, use_llm=False)
    syn = csr_synopsis.build_csr_synopsis(result, title_page=page, sap_result=None, use_llm=False)

    ctx = sc.extract_study_context(result)
    amend = csr_synopsis.detect_amendment(result)

    out = {
        "source_file": str(PROTO),
        "protocol_version_strip": strip_rep,
        "versions_in_file": vers,
        "csr_uses_amended_protocol": bool(strip_rep.get("removed_pages") or len(vers) > 1),
        "study_context": {
            "protocol_number": getattr(ctx.protocol_number, "value", "") if ctx else "",
            "study_id": getattr(ctx.study_id, "value", "") if ctx else "",
            "sponsor": (getattr(ctx.sponsor, "value", "") or "")[:200] if ctx else "",
        },
        "amendment_identity": amend,
        "title_page_protocol_field": page.get("protocol").value if page.get("protocol") else "",
        "title_page_protocol_source": page.get("protocol").source if page.get("protocol") else "",
        "cover_date": getattr(page, "cover_date", ""),
        "synopsis_fields": {},
        "filled_count": syn.filled_count,
    }
    for k, label in csr_synopsis.SYNOPSIS_FIELDS.items():
        f = syn.get(k)
        val = (f.value or "").strip() if f else ""
        out["synopsis_fields"][k] = {
            "label": label,
            "filled": bool(val),
            "source": getattr(f, "source", ""),
            "note": (getattr(f, "note", "") or "")[:300],
            "preview": val[:500] + ("..." if len(val) > 500 else ""),
        }

    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(
        {k: out[k] for k in (
            "source_file",
            "csr_uses_amended_protocol",
            "versions_in_file",
            "protocol_version_strip",
            "study_context",
            "amendment_identity",
            "title_page_protocol_field",
            "cover_date",
            "filled_count",
        )},
        indent=2,
    ))
    missing = [k for k, v in out["synopsis_fields"].items() if not v["filled"]]
    print("MISSING_SYNOPSIS_FIELDS:", ", ".join(missing) or "(none)")


if __name__ == "__main__":
    main()
