"""Dump §2 SYNOPSIS body (until Table of Contents) from a built CSR docx."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

p = Path(
    sys.argv[1]
    if len(sys.argv) > 1
    else r"c:\Users\aashish\Downloads\AI-Tool-Stack\phase38_1\SYNOPSIS_ONLY_BUILD_20261202_195212.docx"
)
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def pt(el):
    return "".join((t.text or "") + (t.tail or "") for t in el.iter(W + "t"))


root = ET.fromstring(zipfile.ZipFile(p).read("word/document.xml"))
body = root.find(W + "body")
in_syn = False
tbl_n = 0
for ch in body:
    tag = ch.tag.split("}")[-1]
    if tag == "p":
        t = pt(ch).strip()
        if t.upper() == "SYNOPSIS":
            in_syn = True
            print("== SYNOPSIS start ==")
            continue
        if in_syn and ("TABLE OF CONTENTS" in t.upper() or t.upper().startswith("3TABLE")):
            print("== TABLE OF CONTENTS (end §2) ==")
            break
        if in_syn and t:
            print("P:", t[:110])
    elif tag == "tbl" and in_syn:
        tbl_n += 1
        rows = ch.findall(W + "tr")
        print(f"-- table {tbl_n}: {len(rows)} rows")
        for tr in rows[:3]:
            cells = tr.findall(W + "tc")
            print("  cols", len(cells), "|", [pt(tc)[:42] for tc in cells])
print(f"total tables in §2: {tbl_n}")