"""Quick parity checks vs 13 Nov reference (no full CSR build)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT.parent / ".env")
load_dotenv(ROOT / ".env")

PDF = Path(
    r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, Placebo-controlled, "
    r"Cross-over Study of Oral Deucrictibant.pdf"
)
REF = Path(
    r"C:\Users\aashish\Downloads\A_Phase_3_Randomized_Double-blind_Placebo-controlled_Cross-o_"
    r"CSR_20261113_133744.pdf"
)


def main() -> int:
    from pip_bridge import extract_pdf
    import csr_builder as cb
    import csr_assembly as asm
    import csr_sections_56 as s56
    import study_context as sc

    if not PDF.is_file():
        print("MISSING", PDF)
        return 1
    r = extract_pdf(PDF.read_bytes(), PDF.name, None)
    ctx = sc.extract_study_context(r)
    page = cb.build_csr_title_page(r, use_llm=False)
    intro_len = len((page.introduction.value or "") or (page.introduction_source or ""))
    checks = {
        "protocol_id": bool("PHA" in (page.get("protocol").value or ctx.protocol_number.value or "")),
        "sponsor": bool((page.get("sponsors").value or ctx.sponsor.value or "").strip()),
        "introduction": intro_len > 500,
        "study_timing": len((page.study_timing.value or "")) > 20,
        "objectives": len((asm.objectives_content(r).markdown or "")) > 80,
        "soa": bool(asm.schedule_of_assessments(r)),
        "teae_abbr": bool((asm.collect_abbreviations([r]) or {}).get("TEAE")),
        "personnel": len(s56.extract_section6_personnel(page, r)) >= 1,
    }
    out = ROOT / "phase38_acceptance" / "PARITY_VERIFY.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {"checks": checks, "all_pass": all(checks.values()), "intro_len": intro_len,
               "protocol": page.get("protocol").value or ctx.protocol_number.value,
               "sponsor": page.get("sponsors").value or ctx.sponsor.value}
    if REF.is_file():
        import fitz
        payload["ref_pages"] = fitz.open(REF).page_count
        payload["notes"] = "Target: key sections populated like 13 Nov (152 pp); rebuild CSR to compare."
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0 if payload["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())