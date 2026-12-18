"""Section-by-section CSR population validation (ICH E3 nested subsections).

Used after content build and/or CSR export to flag empty, placeholder, mis-routed, or
protocol-only content in RESULTS sections. Study-agnostic — no hardcoded study ids.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any
from csr_exc import swallow

_GATED = re.compile(
    r"\[(?:to be completed|to be entered|tbe|not available|data required|from study records|"
    r"from trial|pending|planned\s*—)",
    re.I,
)
_PLANNED_BANNER = re.compile(r"\[PLANNED", re.I)
_CSR_REPORT = re.compile(r"clinical study report", re.I)


@dataclass
class SectionRow:
    section: str
    subsection: str
    title: str
    status: str
    source: str
    detail: str
    preview: str = ""


@dataclass
class ValidationReport:
    study_label: str = ""
    summary: dict = field(default_factory=dict)
    rows: list = field(default_factory=list)
    export_gaps: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "study_label": self.study_label,
            "summary": self.summary,
            "rows": [asdict(r) if isinstance(r, SectionRow) else r for r in self.rows],
            "export_gaps": list(self.export_gaps),
        }


def _text(val) -> str:
    if val is None:
        return ""
    if hasattr(val, "value"):
        return (getattr(val, "value", "") or "").strip()
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, list):
        parts = []
        for x in val:
            t = _text(x)
            if t:
                parts.append(t)
        return "\n".join(parts)
    if isinstance(val, dict):
        return "\n".join(f"{k}: {_text(v)}" for k, v in val.items() if _text(v))
    md = getattr(val, "markdown", None)
    if md:
        return str(md).strip()
    return str(val).strip()


def _preview(text: str, n: int = 90) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    if not t:
        return "—"
    return t if len(t) <= n else t[: n - 1] + "…"


def _status(text: str, *, results_section: bool = False, manual: bool = False) -> tuple[str, str]:
    t = (text or "").strip()
    if not t:
        return ("MANUAL_REQUIRED" if manual else "EMPTY", "No content from build path")
    if _CSR_REPORT.search(t) and results_section:
        return ("FAILED_VALIDATION", "CSR boilerplate or wrong document layer in results section")
    if _PLANNED_BANNER.search(t):
        return ("REVIEW_REQUIRED", "Planned/protocol-labelled content — confirm vs actual conduct")
    if _GATED.search(t):
        return ("PARTIAL", "Placeholder or gated field — needs conduct metadata or TLF")
    if results_section and re.search(r"(?i)\bwill be\b|\bplanned duration\b|\bapproximately\s+\d+\s+weeks", t):
        return ("FAILED_VALIDATION", "Planned language in results section")
    if manual and len(t) < 80:
        return ("MANUAL_REQUIRED", "Short or incomplete manual field")
    return ("POPULATED", "Content present from sources")


def _add(rows: list[SectionRow], sec: str, sub: str, title: str, val, *,
         results: bool = False, manual: bool = False, source: str = "build") -> None:
    t = _text(val)
    st, detail = _status(t, results_section=results, manual=manual)
    rows.append(SectionRow(sec, sub, title, st, source, detail, _preview(t)))


def validate_content_build(
    page,
    *,
    tlf_items=None,
    objectives=None,
    synopsis=None,
    sec5_subs=None,
    personnel=None,
    export_placed: list | None = None,
    export_missing: list | None = None,
    study_label: str = "",
) -> ValidationReport:
    """Validate nested §1–§14 population from csr_builder page + optional export metadata."""
    rows: list[SectionRow] = []
    tlf_items = list(tlf_items or [])

    try:
        import csr_builder as B
        for key, label in B.FIELD_LABELS.items():
            _add(rows, "1", "Title Page", label, page.get(key),
                 manual=key in ("study_dates", "date_of_report"))
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_section_validation")

    try:
        import csr_synopsis as syn
        syn = synopsis or {}
        for key, label in syn.SYNOPSIS_FIELDS.items():
            _add(rows, "2", "Synopsis", label, syn.get(key),
                 manual=key in syn.MANUAL_FIELDS)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_section_validation")

    _add(rows, "3", "—", "Table of contents", "", manual=True)

    for i, node in enumerate(sec5_subs or [], 1):
        _add(rows, "5", f"5.{i}", (node.get("title") or f"5.{i}"), node.get("body"))

    try:
        import csr_export as ce
        for role, occ in [
            ("Principal Investigator", 1), ("Principal Investigator", 2),
            ("Sponsor", 1), ("Sponsor", 2),
            ("Project Managers", 1), ("Medical Adviser", 1),
        ]:
            k = ce.personnel_key(role, occ)
            _add(rows, "6", "Table II", role, (personnel or {}).get(k, ""))
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_section_validation")

    _add(rows, "7", "7", "Introduction", page.get("introduction"))
    _add(rows, "7", "7.1", "Therapeutic area", page.get("therapeutic_area"))
    _add(rows, "7", "7.2", "Rationale", page.get("rationale"))
    _add(rows, "8", "—", "Study objectives", objectives)

    _add(rows, "9", "9.1", "Overall study design", page.get("study_design"))
    _add(rows, "9", "9.1.1", "Study timing", page.get("study_timing"))
    _add(rows, "9", "9.1.2", "Study location", page.get("study_location"))
    _add(rows, "9", "9.3", "Inclusion criteria", page.get("inclusion"))
    _add(rows, "9", "9.3", "Exclusion criteria", page.get("exclusion"))
    for sk, blocks in (getattr(page, "section95", None) or {}).items():
        _add(rows, "9", sk, f"§{sk} narrative", blocks)

    sp10 = getattr(page, "study_population_10", None) or {}
    for k, v in sp10.items():
        _add(rows, "10", k, f"Study population — {k}", v, results=True)

    # §10.1 routing check
    try:
        import csr_export as ce
        disp = ce._sec10_named_tables("10.1", tlf_items)
        for it in disp:
            nm = getattr(it, "name", "") or ""
            if re.search(r"(?i)location\s+by\s+country|participant\s+location", nm):
                rows.append(SectionRow(
                    "10", "10.1", "Disposition TLF routing", "BLOCKED", "tlf",
                    "Country/location table routed to disposition — should be site/demographics",
                    _preview(nm),
                ))
        if not disp:
            rows.append(SectionRow(
                "10", "10.1", "Disposition TLF", "BLOCKED", "tlf",
                "No disposition table identified in TLF set", "—",
            ))
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_section_validation")

    s11 = getattr(page, "section11", None) or {}
    for k, blocks in s11.items():
        _add(rows, "11", k, f"Efficacy — {k}", blocks, results=k.startswith("11."))

    try:
        import csr_section11 as s11m
        route = s11m.efficacy_tlf_routing(tlf_items, study_ctx=getattr(page, "study_context", None))
        prim = any(
            re.search(r"(?i)primary\s+(endpoint|efficacy|analysis)", getattr(t, "name", "") or "")
            for t in (route.get("11.5") or [])
        )
        if not prim:
            rows.append(SectionRow(
                "11", "11.5.1", "Primary efficacy TLF", "BLOCKED", "tlf",
                "No primary efficacy table routed to §11.5", "—",
            ))
        if route.get("11.4") and not s11.get("11.4"):
            pass
        elif s11.get("11.4") and not route.get("11.4"):
            rows.append(SectionRow(
                "11", "11.4", "Study duration", "FAILED_VALIDATION", "protocol",
                "Planned protocol duration without study-duration TLF", _preview(_text(s11.get("11.4"))),
            ))
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_section_validation")

    for k, ev in (getattr(page, "section12_evidence", None) or {}).items():
        _add(rows, "12", k, f"Safety evidence — {k}", ev, results=True)

    _add(rows, "13", "—", "Discussion & conclusions", "", manual=True, results=True)

    _add(rows, "14", "TLF", f"Tables/listings ({len(tlf_items)} items)",
         f"{len(tlf_items)} TLF item(s)" if tlf_items else "")

    export_gaps = list(export_missing or [])
    counts = {}
    for r in rows:
        counts[r.status] = counts.get(r.status, 0) + 1

    return ValidationReport(
        study_label=study_label,
        summary={
            "rows": len(rows),
            "status_counts": counts,
            "export_placed": len(export_placed or []),
            "export_missing": len(export_missing or []),
        },
        rows=rows,
        export_gaps=export_gaps,
    )


def format_report_md(report: ValidationReport) -> str:
    lines = [
        f"# CSR section validation — {report.study_label or 'study'}",
        "",
        "## Summary",
        "",
    ]
    for k, v in (report.summary.get("status_counts") or {}).items():
        lines.append(f"- **{k}**: {v}")
    if report.export_gaps:
        lines.append(f"- **Template headings not found**: {len(report.export_gaps)}")
    lines.extend(["", "## Section register", "",
                  "| Section | Subsection | Title | Status | Detail | Preview |",
                  "|---|---|---|---|---|---|"])
    for r in report.rows:
        lines.append(
            f"| {r.section} | {r.subsection} | {r.title} | {r.status} | {r.detail} | {r.preview} |"
        )
    return "\n".join(lines)
