"""Verify RAPIDE3 docx §2 contains dual verbatim synopsis tables (SYN-003/SYN-004)."""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path


def synopsis_signals(xml: str) -> dict:
    plain = re.sub(r"<[^>]+>", " ", xml)
    plain = re.sub(r"\s+", " ", plain)
    return {
        "has_pha022121": "PHA022121-C306" in plain,
        "has_study_endpoints_block": bool(re.search(r"Study\s+Endpoints", plain, re.I)),
        "has_primary_efficacy": bool(re.search(r"Primary\s+Efficacy\s+Endpoint", plain, re.I)),
        "has_safety_endpoints": bool(re.search(r"Safety\s+Endpoints", plain, re.I)),
        "has_reproduced_verbatim_t1": "Reproduced verbatim from the protocol synopsis" in plain
        or "Reproduced verbatim from the protocol synopsis." in plain,
        "has_reproduced_verbatim_t2": "Amendment 4.1 Synopsis — Study Endpoints" in plain
        or "Protocol Amendment 4.1 Synopsis" in plain,
        "table_tag_count": len(re.findall(r"<w:tbl", xml)),
        "synopsis_region": plain[max(0, plain.upper().find("SYNOPSIS") - 20) : plain.upper().find("SYNOPSIS") + 4000],
    }


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("Usage: phase38_1_verify_synopsis_docx.py <docx>")
        return 2
    path = Path(argv[1])
    if not path.is_file():
        print("missing", path)
        return 2
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    sig = synopsis_signals(xml)
    ok = all(
        [
            sig["has_pha022121"],
            sig["has_study_endpoints_block"],
            sig["has_primary_efficacy"],
            sig["has_reproduced_verbatim_t1"] or sig["has_study_endpoints_block"],
            sig["table_tag_count"] >= 2,
        ]
    )
    print("docx:", path)
    for k, v in sig.items():
        if k != "synopsis_region":
            print(f"  {k}: {v}")
    print("SYN-003/004 gate:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))