from __future__ import annotations

import re
from pathlib import Path

import fitz

PROTO = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments"
    r"\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_1.pdf"
)
OUT = Path(__file__).parent / "RAPIDE3_STUDY_CENTERS.md"


def main() -> None:
    doc = fitz.open(PROTO)
    sites: list[dict[str, str]] = []
    for i in range(doc.page_count):
        for tb in doc[i].find_tables().tables:
            data = tb.extract() or []
            if not data:
                continue
            hdr = " ".join(str(x) for x in data[0] if x).lower()
            if "study site" not in hdr or "principal" not in hdr:
                continue
            for r in data[1:]:
                if len(r) < 4:
                    continue
                pi = (r[0] or "").strip()
                site = (r[2] or "").strip().replace("\n", " ")
                loc = (r[3] or "").strip().replace("\n", " ")
                n = str(r[4] if len(r) > 4 else "").strip()
                if not site and not loc:
                    continue
                if not pi and not site:
                    continue
                sites.append({"country": loc, "site": site, "pi": pi, "enrolled": n})
    doc.close()

    seen: set[tuple[str, str]] = set()
    uniq: list[dict[str, str]] = []
    for s in sites:
        k = (s["country"].lower(), re.sub(r"\s+", " ", s["site"].lower()))
        if k in seen:
            continue
        seen.add(k)
        uniq.append(s)
    uniq.sort(key=lambda x: (x["country"], x["site"]))

    lines = [
        "# RAPIDe-3 study centres",
        "",
        "Source: investigator/site roster table in the composite study package PDF "
        "(supplementary appendix pages embedded in the bundle).",
        "",
        f"**Total sites listed:** {len(uniq)}",
        "",
        "| # | Country | Study site | Principal investigator | Enrolled |",
        "|---:|---|---|---|---:|",
    ]
    for i, s in enumerate(uniq, 1):
        en = s["enrolled"] if s["enrolled"] else "—"
        lines.append(
            f"| {i} | {s['country']} | {s['site']} | {s['pi']} | {en} |"
        )
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {len(uniq)} sites to {OUT}")


if __name__ == "__main__":
    main()
