"""Read §6 Table II from a built CSR docx (no Word COM)."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def cell_text(tc) -> str:
    parts = []
    for t in tc.iter(W + "t"):
        if t.text:
            parts.append(t.text)
        if t.tail:
            parts.append(t.tail)
    return "".join(parts).replace("\xa0", " ").strip()


def table_rows(tbl) -> list[list[str]]:
    rows = []
    for tr in tbl.findall(W + "tr"):
        cells = [cell_text(tc) for tc in tr.findall(W + "tc")]
        rows.append(cells)
    return rows


def find_personnel_table(docx: Path) -> list[list[str]] | None:
    with zipfile.ZipFile(docx) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    if body is None:
        return None
    blocks: list[tuple[str, object]] = []
    for child in body:
        tag = child.tag.split("}")[-1]
        if tag == "p":
            ps = []
            for t in child.iter(W + "t"):
                if t.text:
                    ps.append(t.text)
            blocks.append(("p", "".join(ps).strip()))
        elif tag == "tbl":
            blocks.append(("tbl", table_rows(child)))

    in6 = False
    for kind, data in blocks:
        if kind == "p":
            u = str(data).upper()
            if "INVESTIGATORS AND STUDY ADMINISTRATIVE" in u:
                in6 = True
                continue
            if in6 and "INTRODUCTION" in u and u.strip().startswith(("7", "7.")):
                break
        if kind == "tbl" and in6:
            rows = data
            flat = " ".join(" ".join(r) for r in rows).lower()
            if "principal investigator" in flat and (
                "name and affiliation" in flat or "project managers" in flat
            ):
                return rows

    for kind, data in blocks:
        if kind != "tbl":
            continue
        flat = " ".join(" ".join(r) for r in data).lower()
        if "principal investigator" in flat and "project managers" in flat:
            return data
    return None


def main() -> int:
    docx = Path(
        sys.argv[1]
        if len(sys.argv) > 1
        else r"c:\Users\aashish\Downloads\AI-Tool-Stack\phase38_1\RAPIDE3_CORRECTED_CSR.docx"
    )
    if not docx.is_file():
        print("Missing:", docx)
        return 1
    tbl = find_personnel_table(docx)
    if not tbl:
        print("Table II not found")
        return 2
    print("TABLE II (%d rows)" % len(tbl))
    for r in tbl:
        if len(r) >= 2 and r[0].strip():
            title = r[0].replace("\r", "").strip()
            val = (r[1] if len(r) > 1 else "").replace("\r", "").strip()
            if title.lower() in ("title", "name and affiliation"):
                print("| %s | %s |" % (title, val))
            else:
                print("| %s | %s |" % (title, val or "(empty)"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())