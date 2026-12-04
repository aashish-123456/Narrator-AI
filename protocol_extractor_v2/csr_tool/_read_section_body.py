"""Read body text between two Word heading levels from CSR docx (no COM)."""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def para_text(p) -> str:
    parts = []
    for t in p.iter(W + "t"):
        if t.text:
            parts.append(t.text)
        if t.tail:
            parts.append(t.tail)
    return "".join(parts).replace("\xa0", " ").strip()


def table_plain(tbl) -> str:
    bits = []
    for tr in tbl.findall(W + "tr"):
        row = []
        for tc in tr.findall(W + "tc"):
            row.append(para_text(tc))
        bits.append(" | ".join(row))
    return "\n".join(bits)


def iter_body_blocks(docx: Path):
    with zipfile.ZipFile(docx) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    if body is None:
        return
    for child in body:
        tag = child.tag.split("}")[-1]
        if tag == "p":
            yield ("p", para_text(child))
        elif tag == "tbl":
            yield ("tbl", table_plain(child))


def section_body(docx: Path, heading_match: re.Pattern[str]) -> str:
    blocks = list(iter_body_blocks(docx))
    start = None
    start_level = None
    for i, (kind, text) in enumerate(blocks):
        if kind != "p" or not text:
            continue
        if heading_match.search(text.upper()):
            start = i
            # outline inferred: numbered headings like "7.1" or style-like ALL CAPS short line
            if re.match(r"^7\.1\b", text.strip(), re.I):
                start_level = "7.1"
            break
    if start is None:
        return ""
    out = []
    for kind, text in blocks[start + 1 :]:
        if kind == "p" and text:
            up = text.upper().strip()
            # next sibling heading at same or higher level (7.2, 8, etc.)
            if re.match(r"^7\.2\b", text.strip(), re.I) or (
                up == "RATIONALE FOR THE STUDY" or up.startswith("8 ")
            ):
                break
            if re.match(r"^7\s", text.strip()) and "THERAPEUTIC" not in up:
                break
        if text:
            out.append(text)
    return "\n\n".join(out).strip()


def main() -> int:
    docx = Path(
        sys.argv[1]
        if len(sys.argv) > 1
        else r"c:\Users\aashish\Downloads\AI-Tool-Stack\phase38_1\RAPIDE3_CORRECTED_CSR.docx"
    )
    sec = (sys.argv[2] if len(sys.argv) > 2 else "7.1").strip()
    if not docx.is_file():
        print("Missing:", docx)
        return 1
    if sec == "7.1":
        body = section_body(docx, re.compile(r"THERAPEUTIC\s+AREA|^\s*7\.1"))
    else:
        body = section_body(docx, re.compile(re.escape(sec), re.I))
    print("Section", sec, "body (%d chars):" % len(body))
    print("---")
    print(body if body else "(empty or heading not found)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())