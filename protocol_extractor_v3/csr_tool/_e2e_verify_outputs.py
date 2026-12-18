"""Verify latest CSR DOCX/PDF from Downloads or csr_tool."""
from __future__ import annotations

import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "csr_tool" / "_e2e_output_verify.json"


def audit_docx(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    text = "".join((t.text or "") for t in root.iter(f"{ns}t"))
    tbl = len(list(root.iter(f"{ns}tbl")))
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "chars": len(text),
        "w_tbl": tbl,
        "table_s": len(re.findall(r"(?i)\bTable\s+S\d+", text)),
        "has_pha": "PHA022121-C306" in text,
    }


def audit_pdf(path: Path) -> dict:
    size = path.stat().st_size
    pages = None
    text_len = 0
    try:
        import fitz

        with fitz.open(path) as doc:
            pages = doc.page_count
            text_len = sum(len(doc.load_page(i).get_text()) for i in range(min(5, doc.page_count)))
    except Exception as e:
        return {"path": str(path), "bytes": size, "error": str(e)}
    return {"path": str(path), "bytes": size, "pages": pages, "text_sample_len": text_len}


def find_latest(pattern: str, folder: Path) -> Path | None:
    hits = sorted(folder.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    return hits[0] if hits else None


def main() -> int:
    dl = Path.home() / "Downloads"
    docx = find_latest("*Deucrictibant*_CSR_*.docx", dl) or find_latest("*_CSR_*.docx", dl)
    pdf = find_latest("*Deucrictibant*_CSR_*.pdf", dl) or find_latest("*_CSR_*.pdf", dl)
    local_docx = find_latest("Deucrictibant*.docx", ROOT / "csr_tool")
    report: dict = {"downloads_dir": str(dl)}
    ok = True
    if docx and docx.is_file():
        report["docx"] = audit_docx(docx)
        ok = ok and report["docx"]["bytes"] > 100_000
    elif local_docx:
        report["docx"] = audit_docx(local_docx)
    else:
        report["docx_error"] = "no docx found"
        ok = False
    if pdf and pdf.is_file():
        report["pdf"] = audit_pdf(pdf)
        ok = ok and report["pdf"].get("bytes", 0) > 50_000
    else:
        report["pdf_error"] = "no pdf found"
        ok = False
    report["ok"] = ok
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())