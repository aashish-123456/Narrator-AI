"""Extract CSR §2, §4, §5, §6 from two DOCX files and diff (paragraph + table text)."""
from __future__ import annotations

import difflib
import hashlib
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def _text_from_el(el) -> str:
    parts: list[str] = []
    for t in el.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"):
        if t.text:
            parts.append(t.text)
        if t.tail:
            parts.append(t.tail)
    return "".join(parts)


def docx_blocks(path: Path) -> list[tuple[str, str]]:
    """Ordered (kind, text) — kind is 'p' or 'tbl'."""
    out: list[tuple[str, str]] = []
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find("w:body", NS)
    if body is None:
        return out
    for child in body:
        tag = child.tag.split("}")[-1]
        if tag == "p":
            txt = _text_from_el(child).strip()
            if txt:
                out.append(("p", txt))
        elif tag == "tbl":
            rows = []
            for tr in child.findall(".//w:tr", NS):
                cells = [_text_from_el(tc).strip() for tc in tr.findall("w:tc", NS)]
                rows.append(" | ".join(c for c in cells if c))
            tbl = "\n".join(r for r in rows if r)
            if tbl.strip():
                out.append(("tbl", tbl))
    return out


_SECTIONS: dict[str, tuple[re.Pattern[str], re.Pattern[str]]] = {
    "2": (
        re.compile(r"^SYNOPSIS$", re.I),
        re.compile(r"^TABLE OF CONTENTS$", re.I),
    ),
    "4": (
        re.compile(r"^LIST OF ABBREVIATIONS", re.I),
        re.compile(r"^ETHICS AND REGULATORY APPROVAL$", re.I),
    ),
    "5": (
        re.compile(r"^ETHICS AND REGULATORY APPROVAL$", re.I),
        re.compile(r"^INVESTIGATORS AND STUDY ADMINISTRATIVE STRUCTURE$", re.I),
    ),
    "6": (
        re.compile(r"^INVESTIGATORS AND STUDY ADMINISTRATIVE STRUCTURE$", re.I),
        re.compile(r"^INTRODUCTION$", re.I),
    ),
}


def slice_section(blocks: list[tuple[str, str]], sec_num: str) -> list[tuple[str, str]]:
    start_re, end_re = _SECTIONS[sec_num]
    start_i = None
    for i, (_, txt) in enumerate(blocks):
        if start_re.match(txt.strip()):
            start_i = i
            break
    if start_i is None:
        return []
    end_i = len(blocks)
    for j in range(start_i + 1, len(blocks)):
        _, txt = blocks[j]
        if end_re.match(txt.strip()):
            end_i = j
            break
    return blocks[start_i:end_i]


def section_plain(blocks: list[tuple[str, str]]) -> str:
    lines = []
    for kind, txt in blocks:
        if kind == "tbl":
            lines.append("[TABLE]")
            lines.extend(txt.splitlines())
        else:
            lines.append(txt)
    return "\n".join(lines)


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def diff_report(a: str, b: str, label: str) -> list[str]:
    lines: list[str] = []
    if a == b:
        lines.append(f"  {label}: IDENTICAL (sha {sha(a)})")
        return lines
    lines.append(f"  {label}: CHANGED (A sha {sha(a)} vs B sha {sha(b)})")
    al = a.splitlines()
    bl = b.splitlines()
    diff = list(difflib.unified_diff(al, bl, lineterm="", n=2))
    if len(diff) > 80:
        lines.append(f"    unified diff lines: {len(diff)} (showing first 40)")
        lines.extend("    " + d for d in diff[:40])
        lines.append("    ...")
    else:
        lines.extend("    " + d for d in diff)
    return lines


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: compare_sec246_docx.py <before.docx> <after.docx>")
        return 2
    before = Path(sys.argv[1])
    after = Path(sys.argv[2])
    for p in (before, after):
        if not p.is_file():
            print(f"Missing: {p}")
            return 1

    b_blocks = docx_blocks(before)
    a_blocks = docx_blocks(after)
    report: list[str] = [
        f"Before: {before.name} ({before.stat().st_size} bytes)",
        f"After:  {after.name} ({after.stat().st_size} bytes)",
        f"Whole-doc block sha before/after: {sha(section_plain(b_blocks))} / {sha(section_plain(a_blocks))}",
        "",
    ]
    for sec in ("2", "4", "5", "6"):
        sb = slice_section(b_blocks, sec)
        sa = slice_section(a_blocks, sec)
        pb = section_plain(sb)
        pa = section_plain(sa)
        report.append(f"=== Section {sec} ===")
        report.append(f"  blocks before/after: {len(sb)} / {len(sa)}")
        report.append(f"  chars before/after: {len(pb)} / {len(pa)}")
        report.extend(diff_report(pb, pa, "body"))
        report.append("")
    out_path = before.parent / "SECTION_246_DOCX_DIFF.txt"
    text = "\n".join(report)
    out_path.write_text(text, encoding="utf-8")
    print(text)
    print(f"\nWrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
