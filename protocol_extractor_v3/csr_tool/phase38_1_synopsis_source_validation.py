"""Validate §2 Table 1 & Table 2 against the source protocol synopsis regions."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT.parent / "phase38_1" / "SYNOPSIS_SOURCE_VALIDATION.json"
PROTO = Path(
    r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, Placebo-controlled, "
    r"Cross-over Study of Oral Deucrictibant.pdf"
)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "pip-platform" / "apps" / "api"))

import csr_export as ce
import csr_synopsis
import pip_bridge


def _norm(s: str) -> str:
    s = re.sub(r"[\u00ad\u2011]", "", s or "")
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def _anchor(val: str, n: int = 48) -> str:
    t = _norm(val)
    t = re.sub(r"^•\s*", "", t)
    return t[:n] if len(t) >= n else t


def _value_in_source(val: str, source: str) -> bool:
    if not (val or "").strip():
        return False
    a = _anchor(val, 40)
    if len(a) < 12:
        return _norm(val) in _norm(source)
    return a in _norm(source)


def _check_table(name: str, region: str, rows: list[tuple[str, str]], html: str) -> dict:
    issues: list[str] = []
    row_checks: list[dict] = []
    for lab, val in rows:
        ok = _value_in_source(val, region)
        row_checks.append({
            "label": lab,
            "value_chars": len(val),
            "value_in_source_region": ok,
            "value_preview": (val or "")[:100].replace("\n", " "),
        })
        if not ok and (val or "").strip():
            issues.append(f"{name}: value not found in source region — {lab!r}")
        elif not (val or "").strip():
            row_checks[-1]["value_in_source_region"] = True
            row_checks[-1]["note"] = "empty section header (content in following rows)"
    # key protocol anchors must appear in export HTML
    anchors = []
    if name == "table1":
        anchors = ["PHA022121-C306", "Pharvaris", "Phase 3", "Hereditary"]
    else:
        anchors = ["Primary Efficacy", "PGI-C", "Safety Endpoints", "TEAE"]
    html_hits = {a: a.lower() in (html or "").lower() for a in anchors}
    for a, hit in html_hits.items():
        if not hit:
            issues.append(f"{name}: anchor {a!r} missing from export HTML")
    return {
        "name": name,
        "source_region_chars": len(region or ""),
        "parsed_rows": len(rows),
        "rows_all_in_source": all(r["value_in_source_region"] for r in row_checks),
        "html_chars": len(html or ""),
        "html_anchors": html_hits,
        "row_checks": row_checks,
        "issues": issues,
    }


def main() -> int:
    if not PROTO.is_file():
        print("missing", PROTO)
        return 2
    raw = PROTO.read_bytes()
    res = pip_bridge.extract_pdf(raw, PROTO.name, force=False)
    syn = csr_synopsis.build_csr_synopsis(res, use_llm=False)
    t1_reg = syn.verbatim_table1_region or ""
    t2_reg = syn.verbatim_table2_region or ""
    t1_rows = ce._parse_synopsis_verbatim(t1_reg)
    t2_rows = ce._parse_synopsis_table2_protocol(t2_reg)
    t1_html = ce._synopsis_verbatim_html(syn) or ""
    t2_html = ce._synopsis_table2_verbatim_html(syn) or ""

    r1 = _check_table("table1", t1_reg, t1_rows, t1_html)
    r2 = _check_table("table2", t2_reg, t2_rows, t2_html)

    cross: list[str] = []
    if "study endpoints" in _norm(t1_reg) and "study endpoints" not in _norm(
        " ".join(v for _, v in t1_rows)
    ):
        pass
    if re.search(r"(?i)study\s+endpoints", t1_html) and "Primary Efficacy" not in t1_html:
        cross.append("table1 HTML mentions Study Endpoints without endpoint body (ok if label only)")
    if "Study Endpoints:" in t1_html:
        cross.append("FAIL: Study Endpoints block leaked into table1 HTML")
    t2_labels = " ".join(lab for lab, _ in t2_rows).lower()
    if "primary efficacy" not in t2_labels:
        cross.append("FAIL: table2 missing Primary Efficacy row label")
    if "safety" not in t2_labels:
        cross.append("FAIL: table2 missing Safety row label")

    report = {
        "protocol": str(PROTO),
        "synopsis_amendment": getattr(syn, "synopsis_amendment_label", ""),
        "table1": r1,
        "table2": r2,
        "cross_checks": cross,
        "pass": (
            not r2["issues"]
            and r2["rows_all_in_source"]
            and not any(c.startswith("FAIL") for c in cross)
            and r1["parsed_rows"] >= 10
            and r2["parsed_rows"] >= 3
            and all(r1["html_anchors"].values())
            and all(r2["html_anchors"].values())
        ),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"pass": report["pass"], "table1_rows": r1["parsed_rows"],
                      "table2_rows": r2["parsed_rows"],
                      "issues": r1["issues"] + r2["issues"] + cross}, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())