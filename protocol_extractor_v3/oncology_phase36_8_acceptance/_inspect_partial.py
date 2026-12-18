"""Read-only Phase 36.8 inspection. Does not call extract_pdf or /api/chat."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent
PIPE = ROOT / "oncology_phase36_6_acceptance" / "pipeline_library" / "pip.sqlite"
SRC = ROOT / "oncology_phase36_6_acceptance" / "sources" / "coronary artery disease.pdf"
DOC = "fccb3d2f525c4a2caf46279f12045359"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    con = sqlite3.connect(f"file:{PIPE.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    doc = dict(con.execute(
        "select id, filename, status, page_count, coverage_pct, confidence, error, "
        "file_hash, completed_at, doc_metadata from documents where id=?",
        (DOC,),
    ).fetchone())
    pages = [dict(r) for r in con.execute(
        "select page_number, kind, status, coverage_pct, coverage_detail "
        "from pages where document_id=? order by page_number",
        (DOC,),
    )]
    regions = [dict(r) for r in con.execute(
        """select p.page_number, r.extracting_agent, r.status, r.category, r.notes,
                  length(coalesce(tb.raw_text, '')) as chars
           from regions r
           join pages p on p.id = r.page_id
           left join text_blocks tb on tb.region_id = r.id
           where p.document_id=?""",
        (DOC,),
    )]
    agents = [dict(r) for r in con.execute(
        "select agent, status, duration_ms, error, llm_provider, input_tokens, output_tokens "
        "from agent_runs where document_id=? order by rowid",
        (DOC,),
    )]
    exports = list((PIPE.parent / "objects").rglob(f"*{DOC.replace('-', '')[:8]}*"))
    obj = PIPE.parent / "objects"
    doc_dirs = [p for p in obj.rglob("*") if p.is_dir() and "fccb3d2f" in p.name]
    files = []
    for folder in doc_dirs:
        for path in folder.rglob("*"):
            if path.is_file():
                files.append({"path": str(path.relative_to(PIPE.parent)), "bytes": path.stat().st_size})

    by_agent = Counter((r["extracting_agent"], r["status"]) for r in regions)
    text_pages = sorted({r["page_number"] for r in regions if r["extracting_agent"] == "TextExtractor" and r["status"] == "extracted"})
    text_chars = sum(r["chars"] for r in regions if r["extracting_agent"] == "TextExtractor")
    dup_texts = con.execute(
        """select count(*) from (
             select tb.raw_text from text_blocks tb
             join regions r on r.id = tb.region_id
             join pages p on p.id = r.page_id
             where p.document_id=? and length(tb.raw_text) > 40
             group by tb.raw_text having count(*) > 1
           )""",
        (DOC,),
    ).fetchone()[0]

    pdf = fitz.open(SRC)
    page = pdf[2]
    images = page.get_images(full=True)
    pix = page.get_pixmap(dpi=150)
    page3 = {
        "source_page": 3,
        "chars": len(page.get_text("text") or ""),
        "image_xrefs": len(images),
        "raster_dpi": 150,
        "raster_width": pix.width,
        "raster_height": pix.height,
        "raster_png_bytes": len(pix.tobytes("png")),
        "drawings": len(page.get_drawings()),
    }
    pdf.close()

    report = {
        "document": doc,
        "page_kind_counts": dict(Counter(p["kind"] for p in pages)),
        "page_status_counts": dict(Counter(p["status"] for p in pages)),
        "page3_row": next(p for p in pages if p["page_number"] == 3),
        "region_agent_status": {f"{a}|{s}": n for (a, s), n in sorted(by_agent.items())},
        "text_extractor_pages": len(text_pages),
        "text_extractor_page_min": min(text_pages) if text_pages else None,
        "text_extractor_page_max": max(text_pages) if text_pages else None,
        "text_extractor_chars": text_chars,
        "duplicate_text_groups_over_40_chars": dup_texts,
        "agent_runs": agents,
        "stored_files": files,
        "page3_source_raster": page3,
        "document_coverage_pct": doc["coverage_pct"],
        "coverage_validator_ran": any(a["agent"] == "CoverageValidator" for a in agents),
    }
    (OUT / "_partial_inspect.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps({
        "status": doc["status"],
        "coverage": doc["coverage_pct"],
        "regions": report["region_agent_status"],
        "agent_runs": [(a["agent"], a["status"], a["duration_ms"]) for a in agents],
        "page3": page3,
        "files": len(files),
        "dup_groups": dup_texts,
        "text_chars": text_chars,
    }, indent=2))


if __name__ == "__main__":
    main()
