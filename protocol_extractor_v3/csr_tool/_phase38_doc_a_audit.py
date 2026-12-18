"""Quick Document A (26 Nov CSR) defect scan for phase38_audit."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import fitz

DOC_A = Path(r"c:\Users\aashish\Downloads\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cro_CSR_20261126_131420.pdf")
OUT = Path(__file__).resolve().parents[1] / "phase38_audit" / "DOC_A_SCAN.json"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    d = fitz.open(DOC_A)
    pages = [(i + 1, (d[i].get_text("text") or "")) for i in range(d.page_count)]
    d.close()
    text = "\n".join(t for _, t in pages)

    def page_of(sub: str) -> int | None:
        for pg, t in pages:
            if sub.lower() in t.lower():
                return pg
        return None

    needles = [
        "six column", "no data row", "haemoglobin", "hemoglobin", "white blood",
        "creatinine", "ethics committee", "laboratory assessment",
        "treatment emergent adverse events (teaes)",
        "Table 89", "[to be entered]", "SUMMARY – CONCLUSIONS",
        "Protocol Number", "Amendment 4.1", "TEAE", "treatment-emergent adverse event",
    ]
    hits = {}
    for n in needles:
        i = text.lower().find(n.lower())
        hits[n] = {
            "count": text.lower().count(n.lower()),
            "first_page": page_of(n[:40] if len(n) > 40 else n),
            "snippet": text[i : i + 220].replace("\n", " ") if i >= 0 else "",
        }

    caps = re.findall(r"(?im)^\s*(Table\s+[\w.:S]+)", text)
    dup = [(k, v) for k, v in Counter(x.strip().lower() for x in caps).items() if v > 2]

    bad_sum = []
    for m in re.finditer(
        r"(?is).{0,80}(six columns?|no data rows?|header only).{0,200}"
        r"(haemoglobin|hemoglobin|white blood|creatinine|laboratory)",
        text,
    ):
        start = m.start()
        pg = next((p for p, t in pages if start < sum(len(x[1]) + 1 for x in pages if x[0] <= p)), 1)
        bad_sum.append({"approx_page": pg, "snippet": m.group(0)[:300].replace("\n", " ")})
        if len(bad_sum) >= 5:
            break

    out = {
        "file": str(DOC_A),
        "sha256": _sha(DOC_A),
        "pages": len(pages),
        "chars": len(text),
        "needle_hits": hits,
        "duplicate_table_captions": dup[:15],
        "total_caption_lines": len(caps),
        "degenerate_summary_snippets": bad_sum,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()