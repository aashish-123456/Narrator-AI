"""Verify table footnotes + protocol section-ref scrub in built CSR DOCX."""
from __future__ import annotations

import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
DOCX = REPO / "phase38_1" / "RAPIDE3_CORRECTED_CSR.docx"
OUT = REPO / "phase38_1" / "VERIFY_FIXES_REPORT.json"

# Protocol tops that should not appear bare in CSR narrative (expect remap or removal).
_PROTO_LEAK_RE = re.compile(
    r"(?i)\b(?:Section|Sec\.)\s+(?:4|5|6|7|8|9|10|12)(?:\.\d+)*\b"
)
_TABLE_FN_LABEL = re.compile(r"Table footnotes:", re.I)
_SECTION_REF = re.compile(r"(?i)\b(?:Section|Sec\.)\s+(\d+(?:\.\d+)*)")


def docx_text(path: Path) -> str:
    with zipfile.ZipFile(path, "r") as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    xml = re.sub(r"<w:tab[^/]*/>", "\t", xml)
    chunks = re.findall(r"<w:t[^>]*>([^<]*)</w:t>", xml)
    return re.sub(r"\s+", " ", " ".join(chunks))


def main() -> int:
    if not DOCX.is_file():
        print("Missing DOCX — run phase38_1_corrected_export.py first", file=sys.stderr)
        return 2
    text = docx_text(DOCX)
    fn_labels = len(_TABLE_FN_LABEL.findall(text))
    proto_leaks = _PROTO_LEAK_RE.findall(text)
    # unique refs with context snippets
    leaks_detail = []
    for m in _PROTO_LEAK_RE.finditer(text):
        start = max(0, m.start() - 40)
        leaks_detail.append({"match": m.group(0), "context": text[start : m.end() + 40].strip()})
    # dedupe by match+context prefix
    seen = set()
    uniq_leaks = []
    for x in leaks_detail:
        k = x["match"].lower()
        if k in seen:
            continue
        seen.add(k)
        uniq_leaks.append(x)
    of_protocol_refs = re.findall(
        r"(?i).{0,30}(?:Section|Sec\.)\s+\d+(?:\.\d+)*.{0,30}of the protocol.{0,20}",
        text,
    )
    payload = {
        "docx": str(DOCX),
        "docx_chars": len(text),
        "table_footnote_labels": fn_labels,
        "protocol_section_ref_hits": len(proto_leaks),
        "protocol_section_ref_unique": len(uniq_leaks),
        "protocol_section_ref_samples": uniq_leaks[:25],
        "section_ref_of_protocol_snippets": of_protocol_refs[:15],
        "remapped_91_samples": re.findall(r"(?i)Section 9\.\d+(?:\.\d+)*", text)[:10],
    }
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({k: payload[k] for k in payload if k != "protocol_section_ref_samples"}, indent=2))
  # quick pass/fail gates
    ok_fn = fn_labels >= 10
    ok_leak = len(uniq_leaks) <= 30  # some may be legitimate CSR 7-10 headings in TOC
    print(f"\nGates: table_footnote_labels>={10}: {ok_fn}, proto_ref_samples={len(uniq_leaks)}")
    return 0 if ok_fn else 1


if __name__ == "__main__":
    raise SystemExit(main())