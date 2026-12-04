"""Phase 3 — Results integration reconciliation (§10–12) + RESULTS_EVIDENCE_REGISTRY."""
from __future__ import annotations

import re
import sys

from _phase_common import (
    CANON, OUT, TLF, PROTO, write_csv, pick_csr, docx_text, section_body, load_tlf_items_light,
)

sys.path.insert(0, str(OUT.parent))


def _classify_tlf(name: str, md: str) -> tuple[str, str]:
    blob = f"{name}\n{md[:1200]}"
    if re.search(r"(?i)disposition|screened|randomi", blob):
        return "10.1", "disposition"
    if re.search(r"(?i)protocol\s+deviation", blob):
        return "10.2", "deviation"
    if re.search(r"(?i)demograph|baseline", blob):
        return "11.2", "demographics"
    if re.search(r"(?i)compliance|adherence", blob):
        return "11.3", "compliance"
    if re.search(r"(?i)adverse\s+event|\bteae\b|\bsae\b", blob):
        return "12.2", "adverse_events"
    if re.search(r"(?i)laborator|clinical\s+chem", blob):
        return "12.5", "laboratory"
    if re.search(r"(?i)efficacy|endpoint|primary", blob):
        return "11.5.1", "efficacy"
    if re.search(r"(?i)\bTable\s+S\d+", name):
        return "11.5.1", "supplementary_table"
    return "14", "other"


def run() -> None:
    csr = pick_csr()
    text = docx_text(csr)
    print("Collecting TLF package (this may take several minutes)…", flush=True)
    pkg, page, items = load_tlf_items_light(lambda f, m: None)

    sec10 = []
    for sid, label, pat in [
        ("10.1", "Disposition", r"10\.1.*DISPOSITION|DISPOSITION OF PATIENTS"),
        ("10.2", "Protocol Deviations", r"10\.2|PROTOCOL DEVIATION"),
    ]:
        body = section_body(text, sid, pat)
        sec10.append({
            "section_id": sid,
            "section_title": label,
            "csr_status": "POPULATED" if len(body) > 120 else "THIN",
            "csr_chars": len(body),
            "source_requirement": "Verified TLF disposition/deviation tables",
            "validation_status": "PASS" if len(body) > 120 and "not available" not in body.lower()[:80] else "GAP",
            "notes": "Protocol-only narrative insufficient for results CSR",
        })

    sec11 = []
    for sid, label, pat in [
        ("11.1", "Data Sets Analysed", r"11\.1|DATA SETS"),
        ("11.2", "Demographics", r"11\.2|DEMOGRAPHIC"),
        ("11.3", "Compliance", r"11\.3|COMPLIANCE"),
        ("11.5.1", "Analysis of Efficacy", r"11\.5\.1|ANALYSIS OF EFFICACY"),
    ]:
        body = section_body(text, sid, pat)
        tbl_s = len(re.findall(r"(?i)Table\s+S\d+", body))
        sec11.append({
            "section_id": sid,
            "section_title": label,
            "csr_chars": len(body),
            "table_s_in_section": tbl_s,
            "validation_status": "PASS" if tbl_s > 0 or (sid == "11.1" and len(body) > 80) else "GAP",
        })

    sec12 = []
    for sid, label, pat in [
        ("12.2.2", "AE Incidence", r"12\.2\.2|INCIDENCE OF ADVERSE"),
        ("12.3", "SAE", r"12\.3|SERIOUS ADVERSE"),
        ("12.5", "Laboratory", r"12\.5|LABORATORY"),
    ]:
        body = section_body(text, sid, pat)
        sec12.append({
            "section_id": sid,
            "section_title": label,
            "csr_chars": len(body),
            "has_results_table": "yes" if re.search(r"(?i)\bn\s*\(\s*%\s*\)", body) else "no",
            "validation_status": "GAP" if "no source evidence" in body.lower() else "REVIEW",
        })

    registry = []
    for i, it in enumerate(items, start=1):
        name = getattr(it, "name", "") or f"TLF-{i}"
        md = getattr(it, "markdown", "") or ""
        sec, domain = _classify_tlf(name, md)
        m_ts = re.search(r"(?i)Table\s+S(\d+)", name)
        if m_ts:
            in_csr = "yes" if re.search(rf"(?i)Table\s+S{m_ts.group(1)}\b", text) else "no"
        else:
            in_csr = "yes" if name[:48].lower() in text.lower() else "no"
        registry.append({
            "evidence_id": f"EV-{i:04d}",
            "study_id": CANON,
            "source_document": TLF.name,
            "tlf_name": name[:200],
            "target_csr_section": sec,
            "domain": domain,
            "markdown_chars": len(md),
            "has_numeric_grid": "yes" if "|" in md and len(md) > 200 else "no",
            "in_csr_docx": in_csr,
            "validation_status": "VALIDATED" if in_csr == "yes" else "NOT_EMBEDDED",
            "reviewer_status": "PENDING",
        })

    write_csv(OUT / "SECTION_10_RECONCILIATION.csv", sec10)
    write_csv(OUT / "SECTION_11_EFFICACY_RECONCILIATION.csv", sec11)
    write_csv(OUT / "SECTION_12_SAFETY_RECONCILIATION.csv", sec12)
    write_csv(OUT / "RESULTS_EVIDENCE_REGISTRY.csv", registry)
    (OUT / "PHASE_3_RESULTS.md").write_text(
        f"# Phase 3 — Results integration\n\n"
        f"**CSR:** `{csr.name}`\n"
        f"**TLF items:** {len(items)}\n"
        f"**Embedded in DOCX:** {sum(1 for r in registry if r['in_csr_docx']=='yes')} / {len(registry)}\n\n"
        f"Status: **PARTIAL** until TLF tables appear in §11.5.1/§12/§14.\n",
        encoding="utf-8",
    )
    print(f"Wrote Phase 3 artifacts to {OUT}")


if __name__ == "__main__":
    run()