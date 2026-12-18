"""Compare CSR §9.3.1–9.3.3 against protocol §7.1–7.3 captures."""
from __future__ import annotations

import json
import os
import re
import sys
import zipfile
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import csr_builder
import csr_export as ce
import pip_bridge
from csr_exc import swallow

PROTO = Path(
    os.environ.get(
        "PHASE38_COMPOSITE",
        r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, "
        r"Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf",
    )
)
DOCX = ROOT.parent / "phase38_1" / "RAPIDE3_CORRECTED_CSR.docx"
OUT = ROOT.parent / "phase38_1" / "SEC93_CAPTURE_VERIFY.json"

_NUM_CRIT = re.compile(r"(?m)^\s*(\d+)[.)]\s+")


def _norm(s: str) -> str:
    t = (s or "").lower()
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _num_items(s: str) -> list[str]:
    out = []
    for m in _NUM_CRIT.finditer(s or ""):
        out.append(m.group(1))
    return out


def _protocol_expected(result) -> dict[str, str]:
    page = csr_builder.build_csr_title_page(result, use_llm=False, use_llm_title=False)
    inc_page = (page.inclusion.value or "").strip()
    exc_page = (page.exclusion.value or "").strip()
    wdl_page = (page.withdrawal.value or "").strip()

    def _lift(pats):
        try:
            import csr_section12_evidence as ev

            b = ev.lift_section_blocks(result, pats, "ELIGIBILITY", include_figures=False)
            return (b[0].markdown if b else "") or ""
        except Exception:
            return ""

    inc_lift = _lift(ce._INC_CRIT_PATS)
    exc_lift = _lift(ce._EXC_CRIT_PATS)
    wdl_lift = ce._clean_withdrawal_lift(
        _lift(ce._WDL_CRIT_PATS) or _lift(ce._SEL_WITHDRAWAL_PATS)
    )
    inc = ce._resolve_criteria_text(result, inc_page, inc_lift, "inclusion")
    exc = ce._resolve_criteria_text(result, exc_page, exc_lift, "exclusion")
    wdl = ce._best_criteria_text(wdl_page, wdl_lift)
    wdl = ce._clean_withdrawal_lift(wdl)
    try:
        wdl = csr_builder._reflow_withdrawal(wdl)
    except Exception as _csr_exc:
        swallow(_csr_exc, "csr_tool/phase38_1_sec931_933_verify")
    verb_inc = csr_builder._eligibility_verbatim(
        type("_S", (), {"pdf_bytes": result.pdf_bytes, "pages": []})(), "inclusion"
    )
    verb_exc = csr_builder._eligibility_verbatim(
        type("_S", (), {"pdf_bytes": result.pdf_bytes, "pages": []})(), "exclusion"
    )
    verb_wdl = csr_builder._withdrawal_verbatim(
        type("_S", (), {"pdf_bytes": result.pdf_bytes, "pages": []})()
    )
    return {
        "9.3.1_export_resolve": inc,
        "9.3.2_export_resolve": exc,
        "9.3.3_export_resolve": wdl,
        "proto_7.1_verbatim": verb_inc,
        "proto_7.2_verbatim": verb_exc,
        "proto_7.3_verbatim": verb_wdl,
    }


def _docx_paragraphs(path: Path) -> list[str]:
    with zipfile.ZipFile(path, "r") as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    paras = re.split(r"</w:p>", xml)
    out = []
    for p in paras:
        bits = re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)
        if bits:
            out.append("".join(bits).strip())
    return out


def _sec_between(paras: list[str], start_pat: str, end_pat: str | None) -> str:
    lines: list[str] = []
    inside = False
    for ln in paras:
        up = ln.upper().strip()
        if not inside:
            if re.search(start_pat, up, re.I):
                inside = True
            continue
        if end_pat and re.search(end_pat, up, re.I):
            break
        if re.match(r"^\d+(?:\.\d+)+\s", ln):  # next CSR heading
            if end_pat is None and re.search(end_pat or "^$", up):
                break
        lines.append(ln)
    return "\n".join(lines).strip()


def _csr_sections(paras: list[str]) -> dict[str, str]:
    def grab(start: str, end: str) -> str:
        lines: list[str] = []
        on = False
        for ln in paras:
            t = ln.strip()
            tu = t.upper()
            if not on:
                if t.startswith(start) or start.upper() in tu:
                    on = True
                continue
            if t.startswith(end) or end.upper() in tu:
                break
            if re.match(r"^9\.3\.[0-9]", t) and not t.upper().startswith(start.upper()[:6]):
                break
            lines.append(t)
        return "\n".join(lines).strip()

    inc = grab("9.3.1", "9.3.2")
    exc = grab("9.3.2", "9.3.3")
    wdl = grab("9.3.3", "9.4")
    return {"csr_9.3.1": inc, "csr_9.3.2": exc, "csr_9.3.3": wdl}


def _compare(label: str, proto: str, csr: str) -> dict:
    pn = _num_items(proto)
    cn = _num_items(csr)
    ratio = SequenceMatcher(None, _norm(proto)[:12000], _norm(csr)[:12000]).ratio()
    return {
        "label": label,
        "proto_chars": len(proto or ""),
        "csr_chars": len(csr or ""),
        "proto_numbered_items": len(pn),
        "csr_numbered_items": len(cn),
        "numbered_ids_proto": pn[:20],
        "numbered_ids_csr": cn[:20],
        "token_similarity": round(ratio, 4),
        "ok_count": len(pn) == len(cn) and len(pn) > 0,
        "ok_sim": ratio >= 0.82,
        "proto_lead": (proto or "")[:200],
        "csr_lead": (csr or "")[:200],
    }


def main() -> int:
    if not PROTO.is_file():
        print("Missing protocol", PROTO, file=sys.stderr)
        return 2
    raw = PROTO.read_bytes()
    result = pip_bridge.extract_pdf(raw, PROTO.name, force=False)
    exp = _protocol_expected(result)

    csr_secs = {}
    if DOCX.is_file():
        paras = _docx_paragraphs(DOCX)
        csr_secs = _csr_sections(paras)
    else:
        print("No CSR docx — engine-only check", file=sys.stderr)

    rows = [
        _compare(
            "9.3.1 Inclusion",
            exp["proto_7.1_verbatim"] or exp["9.3.1_export_resolve"],
            csr_secs.get("csr_9.3.1") or exp["9.3.1_export_resolve"],
        ),
        _compare(
            "9.3.2 Exclusion",
            exp["proto_7.2_verbatim"] or exp["9.3.2_export_resolve"],
            csr_secs.get("csr_9.3.2") or exp["9.3.2_export_resolve"],
        ),
        _compare(
            "9.3.3 Withdrawal",
            exp["proto_7.3_verbatim"] or exp["9.3.3_export_resolve"],
            csr_secs.get("csr_9.3.3") or exp["9.3.3_export_resolve"],
        ),
    ]
    payload = {
        "protocol_pdf": str(PROTO),
        "csr_docx": str(DOCX) if DOCX.is_file() else None,
        "comparisons": rows,
        "pass_all": all(r["ok_count"] and r["ok_sim"] for r in rows),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0 if payload["pass_all"] else 1


if __name__ == "__main__":
    raise SystemExit(main())