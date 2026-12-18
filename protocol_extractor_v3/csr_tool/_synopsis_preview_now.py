"""Print §2 synopsis Table 1 + Table 2 as built after template/protocol rules."""
from __future__ import annotations

import os
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("CSR_SYNOPSIS_TABLE1_BACKFILL", "0")
os.environ.setdefault("CSR_SYNOPSIS_TABLE2_MODE", "template")
os.environ.setdefault("CSR_SYNOPSIS_VERBATIM_TABLE", "1")

import csr_export as ce  # noqa: E402
import csr_synopsis  # noqa: E402
import pip_bridge  # noqa: E402

PROTO = Path(
    r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, Placebo-controlled, "
    r"Cross-over Study of Oral Deucrictibant.pdf"
)
OUT = ROOT.parent / "phase38_1" / "SYNOPSIS_BUILD_PREVIEW.md"


def _clip(s: str, n: int = 220) -> str:
    t = (s or "").strip().replace("\n", " / ")
    return t if len(t) <= n else t[: n - 3] + "..."


def main() -> int:
    if not PROTO.is_file():
        print("missing", PROTO)
        return 2
    res = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name, None)
    syn = csr_synopsis.build_csr_synopsis(res, use_llm=False)
    t1 = ce._synopsis_rows_from_syn(syn)
    t2 = ce._synopsis_table2_template_rows(syn)
    prov = getattr(syn, "synopsis_amendment_label", "") or "protocol synopsis"

    lines = [
        "# Synopsis build preview (after Table1=protocol / Table2=template)",
        "",
        f"- **Source:** {prov}",
        f"- **Table 1 rows:** {len(t1)} (from `verbatim_table1_region`)",
        f"- **Table 2 rows:** {len(t2)} (CSR template labels)",
        "",
        "## Table 1 — protocol verbatim",
        "",
        "| # | Label (protocol) | Value (preview) |",
        "|---:|---|---|",
    ]
    for i, (lab, val) in enumerate(t1, 1):
        lab_e = (lab or "").replace("|", "\\|")
        val_e = _clip(val).replace("|", "\\|")
        lines.append(f"| {i} | {lab_e} | {val_e} |")

    lines += [
        "",
        "## Table 2 — CSR template + protocol endpoints",
        "",
    ]
    for lab, val in t2:
        lines.append(f"### {lab}")
        lines.append("")
        body = (val or "").strip()
        lines.append("```text")
        lines.append(body if len(body) <= 8000 else body[:7997] + "\n...")
        lines.append("```")
        lines.append("")

    text = "\n".join(lines)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(text[:12000])
    if len(text) > 12000:
        print(f"\n... truncated console output; full preview: {OUT}")
    else:
        print(f"\nFull preview file: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())