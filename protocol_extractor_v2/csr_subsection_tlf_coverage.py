"""Pre-population TLF ↔ CSR subsection coverage (deterministic, model-free).

Before finishing §10–§14 (or context transitions), the pipeline must know whether
identity-valid TLF artifacts exist for each subsection's expected table families
(PART II-B / content contracts). This module scans the TLF inventory and returns
a per-subsection report for injection into LLM prompts and `_build_contexts`.

Semantic GPT-OSS routing (evidence_router bundles) is optional and separate; this
layer always runs so gating (G4) can be applied even when the router was not clicked.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal
from csr_exc import swallow

TlfStatus = Literal["placed", "pending", "not_applicable", "optional_absent"]


@dataclass
class SubsectionTlfCoverage:
    section_id: str
    heading: str
    expects_observed_tlf: bool
    expected_table_type: str
    matched_titles: list[str] = field(default_factory=list)
    candidate_count: int = 0
    status: TlfStatus = "not_applicable"
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "section_id": self.section_id,
            "heading": self.heading,
            "expects_observed_tlf": self.expects_observed_tlf,
            "expected_table_type": self.expected_table_type,
            "matched_titles": list(self.matched_titles),
            "candidate_count": self.candidate_count,
            "status": self.status,
            "notes": self.notes,
        }


def _item_title(it: Any) -> str:
    if isinstance(it, dict):
        return str(it.get("name") or it.get("title") or "").strip()
    return str(getattr(it, "name", None) or getattr(it, "title", None) or "").strip()


def _item_text(it: Any) -> str:
    if isinstance(it, dict):
        return "\n".join(str(it.get(k, "") or "") for k in ("name", "title", "markdown", "footnote", "summary"))
    return "\n".join(str(getattr(it, a, "") or "") for a in ("name", "title", "markdown", "footnote", "summary", "caption"))


def _signature_match(domain: str, it: Any) -> bool:
    if not domain:
        return False
    try:
        import csr_content_contracts as cc

        sig = cc.concept_signature(domain)
    except Exception:
        return False
    accept = sig.get("accept") or ""
    reject = sig.get("reject") or ""
    txt = _item_text(it)
    if reject and re.search(reject, txt, re.I):
        return False
    if accept and re.search(accept, txt, re.I):
        return True
    return False


def _expects_observed_tlf(contract) -> bool:
    """True when missing TLF should trigger G4 observed-result gating (not optional admin tables)."""
    status = getattr(contract, "primary_evidence_status", "")
    sources = set(getattr(contract, "expected_source_types", []) or [])
    if "TLF" not in sources:
        return False
    if status == "ACTUAL":
        return bool(getattr(contract, "expected_tables", False) or getattr(contract, "expected_figures", False)
                    or getattr(contract, "expected_listings", False))
    return False


def build_subsection_tlf_coverage(
    tlf_items: list | None,
    *,
    study_ctx=None,
    headings=None,
    section_ids: list[str] | None = None,
) -> dict[str, SubsectionTlfCoverage]:
    """Scan TLF items against CSR content contracts; return {section_id -> coverage row}."""
    import csr_content_contracts as cc
    import evidence_router as er

    items = list(tlf_items or [])
    contracts = cc.build_all_contracts(headings)
    if section_ids:
        contracts = {k: v for k, v in contracts.items() if k in section_ids}

    profiles = er.profiles_from(tlf_items=items) if items else []
    out: dict[str, SubsectionTlfCoverage] = {}

    for sec, contract in contracts.items():
        table_type = ""
        try:
            table_type = contract.to_dict().get("expected_table_type") or ""
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_subsection_tlf_coverage")
        expects = _expects_observed_tlf(contract)
        row = SubsectionTlfCoverage(
            section_id=sec,
            heading=contract.heading_title,
            expects_observed_tlf=expects,
            expected_table_type=table_type,
        )
        if not expects:
            row.status = "not_applicable"
            out[sec] = row
            continue

        er_contract = er.derive_contract(sec, contract.heading_title)
        domain = er_contract.get("domain") or contract.domain or ""

        det = er.deterministic_select(items, er_contract, study_ctx=study_ctx)
        cands = er.candidate_retrieval(er_contract, profiles, study_ctx=study_ctx) if profiles else []

        titles: list[str] = []
        seen: set[str] = set()

        def _add(it: Any) -> None:
            t = _item_title(it)
            if not t:
                t = str(getattr(it, "key", "") or "")
            if t and t not in seen:
                seen.add(t)
                titles.append(t)

        for it in det:
            _add(it)
        for prof in cands:
            obj = prof.get("_obj")
            if obj is not None and (_signature_match(domain, obj) or domain in er.classify_domains(obj)):
                _add(obj)

        for it in items:
            if _signature_match(domain, it):
                _add(it)

        row.matched_titles = titles
        row.candidate_count = len(cands)
        if titles:
            row.status = "placed"
        else:
            row.status = "pending"
            row.notes = "No identity-valid TLF of the expected family was matched for this subsection."
        out[sec] = row

    return out


def tlf_names_by_section(coverage: dict[str, SubsectionTlfCoverage] | None) -> dict[str, list[str]]:
    """{subsection_id -> [table titles]} for context synthesis (only placed rows)."""
    if not coverage:
        return {}
    return {
        sec: list(row.matched_titles)
        for sec, row in coverage.items()
        if row.status == "placed" and row.matched_titles
    }


def merge_tlf_by_section(*maps: dict[str, list[str]] | None) -> dict[str, list[str]]:
    """Later maps override / extend earlier ones without duplicate titles."""
    out: dict[str, list[str]] = {}
    for m in maps:
        if not m:
            continue
        for sec, names in m.items():
            bucket = out.setdefault(sec, [])
            for n in names or []:
                if n and n not in bucket:
                    bucket.append(n)
    return out


def coverage_prompt_block(
    coverage: dict[str, SubsectionTlfCoverage] | None,
    *,
    phase: str = "10-14",
    max_rows: int = 48,
) -> str:
    """Markdown block for LLM user prompts — mandatory pre-completion TLF check."""
    if not coverage:
        return (
            "TOOL TLF SUBSECTION COVERAGE: (empty — no TLF package supplied). "
            "For every §10–§12 leaf that expects observed results, apply G4 "
            "`[to be entered — <what> from the study's TLF outputs]` once per subsection."
        )
    lines = [
        "TOOL TLF SUBSECTION COVERAGE (deterministic pre-check — run BEFORE you finalize each subsection):",
        "For each row: if status=pending and expects_observed_tlf=true, you MUST NOT invent results; "
        "use one G4 gate sentence for that subsection (or embed tables only for status=placed titles).",
        "If status=placed, search the TLF PACKAGE for those titles and place/summarize them under that subsection only.",
        "",
        "section_id | status | expected_table_type | matched_tlf_titles",
        "---|---|---|---",
    ]
    rows = sorted(coverage.values(), key=lambda r: r.section_id)
    if phase == "10-14":
        rows = [r for r in rows if r.section_id.startswith(("10.", "11.", "12.", "10", "11", "12", "14"))]
    shown = 0
    for r in rows:
        if not r.expects_observed_tlf and r.status == "not_applicable":
            continue
        titles = "; ".join(r.matched_titles[:6]) if r.matched_titles else "—"
        if len(r.matched_titles) > 6:
            titles += f" (+{len(r.matched_titles) - 6} more)"
        lines.append(f"{r.section_id} | {r.status} | {r.expected_table_type or r.heading} | {titles}")
        shown += 1
        if shown >= max_rows:
            lines.append("... (truncated)")
            break
    pending = [r.section_id for r in rows if r.status == "pending" and r.expects_observed_tlf]
    placed = [r.section_id for r in rows if r.status == "placed"]
    lines.append("")
    lines.append(f"Summary: placed={len(placed)} pending_g4={len(pending)}")
    if pending:
        lines.append("Pending (require G4, no fabricated numbers): " + ", ".join(pending[:24]))
    return "\n".join(lines)
