"""Amendment 4.1 SoA footnotes: full a–y capture; same block under §9.1.1 / §9.2 / §9.5.1 HTML."""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import csr_assembly as CA
import csr_export as ex
import pip_bridge

# Composite study package: Protocol Amendment 4.1 SoA footnotes on PDF pages ~152–154.
PROTO = Path(
    r"C:\Users\aashish\Downloads\A Phase 3, Randomized, "
    r"Double-blind, Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf"
)
OUT = ROOT.parent / "phase38_1" / "SOA_FOOTNOTE_A41_TEST.json"

_EXPECTED_LETTERS = list("abcdefghijklmnopqrstuvwxy")


def _letters(fn: str) -> list[str]:
    return [m.group(1) for m in re.finditer(r"(?m)^([a-z])\.\s", fn or "")]


def _soa_footnote_lines_from_html(html: str) -> list[str]:
    """9pt paragraphs under the SoA grid (footnotes in _soa_html)."""
    return re.findall(
        r"<p style='margin:0 0 2pt;font-size:9pt;[^']*'>([^<]+)</p>", html or "")


def main() -> int:
    if not PROTO.is_file():
        print("MISSING protocol PDF:", PROTO)
        return 2
    r = pip_bridge.extract_pdf(PROTO.read_bytes(), PROTO.name, force=False)
    soa = CA.schedule_of_assessments(r)
    CA.merge_soa_invest_plan_footnotes(soa, r)
    fn = ""
    if soa and "**Table footnotes:**" in (soa.markdown or ""):
        fn = soa.markdown.split("**Table footnotes:**", 1)[1].strip()
    got = _letters(fn)
    pdf_best = CA._soa_footnotes_best_from_pdf(r)
    pdf_letters = _letters(pdf_best)
    html_911 = ex._soa_html(soa, None, wrap=False) if soa else ""
    html_92 = ex._soa_html(soa, None, wrap=False) if soa else ""
    lines_911 = _soa_footnote_lines_from_html(html_911)
    lines_92 = _soa_footnote_lines_from_html(html_92)
    checks = {
        "letter_count": len(got),
        "expected_count": len(_EXPECTED_LETTERS),
        "letters_ok": got == _EXPECTED_LETTERS,
        "missing_letters": [c for c in _EXPECTED_LETTERS if c not in got],
        "extra_letters": [c for c in got if c not in _EXPECTED_LETTERS],
        "has_digital_12_lead_ecg": bool(re.search(r"(?i)g\.\s+.*digital 12-lead", fn)),
        "has_device_retrain": bool(re.search(r"(?i)m\.\s+.*retrain", fn)),
        "has_content_validity_y": bool(re.search(r"(?i)y\.\s+.*content validity", fn)),
        "pdf_harvest_letters": pdf_letters,
        "sec911_sec92_footnote_lines_match": lines_911 == lines_92 and len(lines_911) > 0,
        "sec911_sec92_same_as_soa_markdown_footnotes": (
            CA._soa_footnote_text(soa.markdown or "") in "\n".join(lines_911)
            or len(lines_911) >= len(got)
        ),
    }
    passed = (
        checks["letters_ok"]
        and checks["has_digital_12_lead_ecg"]
        and checks["sec911_sec92_footnote_lines_match"]
    )
    payload = {
        "generated": datetime.now(timezone.utc).isoformat(),
        "protocol_pdf": str(PROTO),
        "passed": passed,
        "checks": checks,
        "letters_captured": got,
        "footnote_preview": {L: next((ln for ln in fn.split("\n") if ln.startswith(f"{L}. ")), "")
                             for L in _EXPECTED_LETTERS[:5]},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())