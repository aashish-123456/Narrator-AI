"""Sample TLF tables + figures: grid, footnotes, symbols, summary hooks (RAPIDE3 composite)."""
from __future__ import annotations

import json
import os
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CSR_SOA_DUPLICATE_SECTIONS", "1")
os.environ.setdefault("CSR_STRIP_TABLE_SYMBOLS", "0")

import csr_assembly as CA
import csr_export as ce
import csr_figures as CF
import csr_table_intelligence as tic
import pip_bridge
import study_package_gate as spg

PROTO = Path(
    os.environ.get(
        "PHASE38_COMPOSITE",
        r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, "
        r"Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf",
    )
)
OUT = ROOT.parent / "phase38_1" / "TLF_FIGURE_SAMPLE_VERIFY.json"
DOCX = ROOT.parent / "phase38_1" / "RAPIDE3_CORRECTED_CSR.docx"


def _sym(s: str) -> list[str]:
    return sorted({c for c in re.findall(r"[\*†‡§¶¥‖^ⁿ]", s or "")})


def _snippet(s: str, n: int = 420) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[:n] + "…"


def _grid_preview(md: str, max_rows: int = 6) -> str:
    lines = [ln for ln in (md or "").splitlines() if ln.strip().startswith("|")]
    return "\n".join(lines[: max_rows + 2])


def _docx_tlf_snippets(xml: str, limit: int = 3) -> list[dict]:
    plain = re.sub(r"<[^>]+>", "\n", xml)
    plain = re.sub(r"\n+", "\n", plain)
    hits = []
    for m in re.finditer(r"Table footnotes:", plain):
        start = max(0, m.start() - 1200)
        chunk = plain[start : m.start() + 600]
        summ_m = re.search(r"(?is)(Table S\d+|Table \d+[^\\n]{0,80}).{0,200}(The table )", chunk)
        hits.append(
            {
                "near_caption": summ_m.group(1)[:120] if summ_m else "",
                "footnotes_preview": _snippet(chunk[m.start() - start :], 500),
            }
        )
        if len(hits) >= limit:
            break
    return hits


def main() -> int:
    if not PROTO.is_file():
        print("Missing protocol", PROTO)
        return 2
    raw = PROTO.read_bytes()
    r = pip_bridge.extract_pdf(raw, PROTO.name, force=False)
    soa = CA.schedule_of_assessments(r)

    sources = [("protocol", r)]
    tv = spg.embedded_tlf_view(r, getattr(r, "document_id", "DOC"))
    if tv is not None:
        sources.append(("tlf", tv))
    items, dropped = CA.collect_tlf_items(sources)
    items = CA.enrich_table_captions_and_footnotes(items, r)
    items, _ = CA.dedupe_tlf_items(items)

    figs = CF.collect_figures(protocol_result=r)

    table_samples = []
    pick_names = []
    for pat in (r"Table S1", r"Schedule", r"Table 1", r"Table S2", r"Disposition", r"Table"):
        for it in items:
            if pat.lower() in (it.name or "").lower() and it.name not in pick_names:
                pick_names.append(it.name)
                md = it.markdown or ""
                fn = it.footnote or ""
                fam = tic.classify_table_family(it.name, md, footnote=fn)
                det_summ = ce._md_table_summary(md, fn) if "|" in md else ""
                facts = CA._table_facts(md, fn)
                table_samples.append(
                    {
                        "name": it.name,
                        "family": fam.value,
                        "key": it.key,
                        "has_grid": bool(re.search(r"^\s*\|", md, re.M)),
                        "grid_rows": len(
                            [ln for ln in md.splitlines() if ln.strip().startswith("|")]
                        ),
                        "symbols_in_grid": _sym(md),
                        "footnote_chars": len(fn),
                        "footnote_preview": _snippet(fn, 700),
                        "grid_preview": _grid_preview(md),
                        "deterministic_summary": det_summ,
                        "verified_facts": facts,
                        "checks": {
                            "footnote_present": bool(fn.strip()),
                            "symbols_preserved": bool(_sym(md)) or fam
                            != tic.TableFamily.SCHEDULE_OF_ASSESSMENTS,
                            "grid_nonempty": len(md.strip()) > 40,
                        },
                    }
                )
                if len(table_samples) >= 5:
                    break
        if len(table_samples) >= 5:
            break

    soa_sample = {}
    if soa and (soa.markdown or ""):
        smd = soa.markdown
        sfn = getattr(soa, "footnote", "") or ""
        if "**Table footnotes:**" in smd:
            _, _, tail = smd.partition("**Table footnotes:**")
            sfn = sfn or tail.strip()
        soa_sample = {
            "name": soa.name,
            "symbols_in_grid": _sym(smd),
            "footnote_chars": len(sfn),
            "footnote_preview": _snippet(sfn, 600),
            "grid_preview": _grid_preview(smd, 8),
            "deterministic_summary": ce._md_table_summary(smd, sfn),
            "checks": {
                "table_not_image": "|" in smd,
                "has_x_marks": "X" in smd or "x" in smd.lower(),
            },
        }

    fig_samples = []
    for fig in figs[:5]:
        fig_samples.append(
            {
                "number": fig.number,
                "title": _snippet(fig.title, 200),
                "type": fig.figure_type,
                "footnote_chars": len((fig.footnote or "").strip()),
                "footnote_preview": _snippet(fig.footnote, 500),
                "surrounding_preview": _snippet(fig.surrounding, 300),
                "has_explanation": bool(
                    (fig.para1 or "").strip() or (fig.para2 or "").strip()
                ),
                "explanation_preview": _snippet(
                    " ".join(x for x in (fig.para1, fig.para2) if x), 400
                ),
            }
        )

    docx_snippets = []
    if DOCX.is_file():
        with zipfile.ZipFile(DOCX) as z:
            xml = z.read("word/document.xml").decode("utf-8", errors="replace")
        docx_snippets = _docx_tlf_snippets(xml)

    report = {
        "protocol": str(PROTO),
        "tables_collected": len(items),
        "tables_dropped_on_collect": len(dropped or []),
        "figures_collected": len(figs),
        "soa": soa_sample,
        "table_samples": table_samples,
        "figure_samples": fig_samples,
        "docx_export_footnote_snippets": docx_snippets,
        "gate_summary": {
            "tables_with_footnotes": sum(1 for t in table_samples if t["checks"]["footnote_present"]),
            "tables_with_symbols": sum(
                1 for t in table_samples if t["symbols_in_grid"]
            ),
            "figures_with_footnotes": sum(
                1 for f in fig_samples if f["footnote_chars"] > 20
            ),
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Wrote", OUT)
    print("tables", len(items), "figures", len(figs))
    print("sample tables", len(table_samples))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())