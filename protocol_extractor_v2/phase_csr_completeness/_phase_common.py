"""Shared paths/helpers for phase_csr_completeness deliverables."""
from __future__ import annotations

import csv
import hashlib
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent
ATT = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments"
    r"\ceaceebc-c80b-46cf-8d57-47b138c08176"
)
PROTO = ATT / "A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf"
TLF = ATT / "Tables_and_figures.pdf"
TEMPLATE = Path(r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_Version 2.0.doc")
CANON = "PHA022121-C306"
EXPECTED_TEMPLATE_SHA = "c2434c646ca4441b06bb0735ead8d1a00e85da8d3fc3bf782dc8f0747875dd77"

CSR_CANDIDATES = [
    OUT / "CORRECTED_CSR.docx",
    Path(r"c:\Users\aashish\Downloads\Deucrictibant_CSR_openrouter.docx"),
    ROOT / "csr_tool" / "Deucrictibant_reference_build.docx",
    ROOT / "csr_tool" / "Deucrictibant_openrouter_e2e.docx",
]
BUILD_REPORT = ROOT / "csr_tool" / "_reference_build_report.json"


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    keys = list(rows[0].keys())
    for r in rows[1:]:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def pick_csr() -> Path:
    for p in CSR_CANDIDATES:
        if p.is_file():
            return p
    raise FileNotFoundError("No CSR DOCX found")


def docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return "".join((t.text or "") + "\n" for t in root.iter(f"{ns}t"))


def docx_metrics(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    text = "".join((t.text or "") for t in root.iter(f"{ns}t"))
    return {
        "bytes": path.stat().st_size,
        "chars": len(text),
        "w_tbl": len(list(root.iter(f"{ns}tbl"))),
        "table_s": len(re.findall(r"(?i)\bTable\s+S\d+", text)),
        "figure_s": len(re.findall(r"(?i)\bFigure\s+S\d+", text)),
    }


def file_sha256(path: Path) -> str:
    if not path.is_file():
        return "MISSING"
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def section_body(text: str, sid: str, title_pat: str, limit: int = 8000) -> str:
    m = re.search(title_pat, text, re.I)
    if not m:
        return ""
    rest = text[m.end() : m.end() + limit]
    nxt = re.search(r"(?m)\d{1,2}(?:\.\d+){0,3}\s+[A-Z]", rest)
    return (rest[: nxt.start()] if nxt else rest).strip()


def _ensure_extractor_paths() -> None:
    import sys

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    pip_api = ROOT.parent / "pip-platform" / "apps" / "api"
    if pip_api.is_dir() and str(pip_api) not in sys.path:
        sys.path.insert(0, str(pip_api))


def load_tlf_items_light(progress=None):
    """Collect TLF CSRItems once (uses pip_bridge; required for evidence registry)."""
    _ensure_extractor_paths()
    from csr_tool.csr_build_package import extract_package

    pkg, page, items, *_ = extract_package(
        PROTO, tlf_path=TLF if TLF.is_file() else None, progress=progress
    )
    return pkg, page, items