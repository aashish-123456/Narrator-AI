"""Build §2 synopsis + §4 abbreviations with LLM and write human-readable outputs."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

PROTO = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments"
    r"\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_1.pdf"
)


def main() -> None:
    import csr_assembly
    import csr_builder
    import csr_synopsis
    import pip_bridge

    raw = PROTO.read_bytes()
    result = pip_bridge.extract_pdf(raw, PROTO.name)
    page = csr_builder.build_csr_title_page(result, use_llm=True)
    syn = csr_synopsis.build_csr_synopsis(
        result, title_page=page, sap_result=None, use_llm=True)
    abbr = csr_assembly.abbreviations_table([result], use_llm=True)

    # §2 — ICH rows
    sec2_lines = ["# Section 2 — SYNOPSIS (LLM build)", ""]
    sec2_json = {}
    for label, parts in csr_synopsis.SYNOPSIS_ROWS:
        segs = []
        for key, sub in parts:
            c = syn.get(key)
            v = (c.value or "").strip()
            tag = ""
            if c.note and ("AI" in c.note or "†" in c.note or "summarized" in c.note.lower()):
                tag = f" [{c.note}]"
            elif c.note:
                tag = f" ({c.note})"
            if not v:
                v = "[to be entered]"
            line = f"{sub} {v}".strip() if sub else v
            segs.append(line + tag)
        cell = " | ".join(segs) if len(segs) > 1 else segs[0]
        sec2_lines.append(f"## {label}")
        sec2_lines.append(cell)
        sec2_lines.append("")
        sec2_json[label] = {"parts": parts, "display": cell}

    sec2_md = OUT / "SECTION_2_SYNOPSIS_LLM.md"
    sec2_md.write_text("\n".join(sec2_lines), encoding="utf-8")
    (OUT / "SECTION_2_SYNOPSIS_LLM.json").write_text(
        json.dumps(sec2_json, indent=2, ensure_ascii=False), encoding="utf-8")

    # §4
    sec4_lines = [
        "# Section 4 — List of Abbreviations (LLM build)",
        "",
        f"Total rows: {len(abbr)}",
        "",
        "| Abbreviation | Definition | Source |",
        "|---|---|---|",
    ]
    for row in abbr:
        a = row[0] if len(row) > 0 else ""
        d = row[1] if len(row) > 1 else ""
        s = row[2] if len(row) > 2 else ""
        sec4_lines.append(f"| {a} | {d} | {s} |")

    sec4_md = OUT / "SECTION_4_ABBREVIATIONS_LLM.md"
    sec4_md.write_text("\n".join(sec4_lines), encoding="utf-8")
    (OUT / "SECTION_4_ABBREVIATIONS_LLM.json").write_text(
        json.dumps(
            [{"abbrev": r[0], "definition": r[1], "source": r[2] if len(r) > 2 else ""} for r in abbr],
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print(f"Synopsis fields filled: {syn.filled_count}/{len(csr_synopsis.AUTO_FIELDS)}")
    print(f"Abbreviations: {len(abbr)} rows")
    print(f"Wrote {sec2_md.name}, {sec4_md.name}")
    print("\n--- §2 SYNOPSIS (preview) ---\n")
    print("\n".join(sec2_lines[:80]))
    if len(sec2_lines) > 80:
        print(f"\n... ({len(sec2_lines) - 80} more lines in {sec2_md.name})")
    print("\n--- §4 ABBREVIATIONS (first 25 rows) ---\n")
    for line in sec4_lines[:30]:
        print(line)
    print(f"\n... full table in {sec4_md.name}")


if __name__ == "__main__":
    main()
