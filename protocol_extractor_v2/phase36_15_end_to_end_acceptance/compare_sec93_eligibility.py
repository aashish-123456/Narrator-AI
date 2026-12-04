"""Compare CSR §9.3.1–9.3.3 vs protocol inclusion / exclusion / withdrawal (verbatim extract)."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import csr_builder as cb
import phase36_15_protocol_evidence as ev

DEFAULT_PROTO = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments"
    r"\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_1.pdf"
)
FALLBACK_PROTO = Path(
    r"C:\Users\aashish\Downloads"
    r"\A Phase 3, Randomized, Double-blind, Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf"
)


def _resolve_proto(path: str | None) -> Path:
    if path:
        p = Path(path)
        if p.is_file():
            return p
        raise SystemExit(f"Protocol not found: {p}")
    if DEFAULT_PROTO.is_file():
        return DEFAULT_PROTO
    if FALLBACK_PROTO.is_file():
        return FALLBACK_PROTO
    raise SystemExit("No protocol PDF found (set --protocol)")


def _extract_between(full: str, start: re.Pattern[str], stop: re.Pattern[str]) -> str:
    best = ""
    for m in start.finditer(full):
        rest = full[m.end() :]
        if len(rest) < 150:
            continue
        sm = stop.search(rest)
        chunk = (rest[: sm.start()] if sm else rest[:20000]).strip()
        if len(chunk) > len(best):
            best = chunk
    return best


def _proto_sections(proto_bytes: bytes) -> dict[str, str]:
    """Protocol §7.1 / §7.2 / §7.3 body (Amendment 4.1-aware), not synopsis echo."""
    full = _csr_full_text(proto_bytes)
    inc = _extract_between(
        full,
        re.compile(
            r"(?im)7\.1\.\s*\n\s*Participant Inclusion Criteria\s*\n\s*Participants must meet all"
        ),
        re.compile(r"(?im)7\.2\.\s*\n\s*Participant Exclusion Criteria"),
    )
    inc = re.sub(r"(?is)^Participants must meet all[^\n]*\n", "", inc)
    exc = _extract_between(
        full,
        re.compile(
            r"(?im)7\.2\.\s*\n\s*Participant Exclusion Criteria\s*\n\s*Participants who meet any"
        ),
        re.compile(r"(?im)7\.3\.\s*\n\s*Participant Withdrawal Criteria"),
    )
    exc = re.sub(r"(?is)^Participants who meet any[^\n]*\n", "", exc)
    wdl = _extract_between(
        full,
        re.compile(r"(?im)7\.3\.\s*\n\s*Participant Withdrawal Criteria"),
        re.compile(r"(?im)8\.\s*\n\s*TREATMENT OF PARTICIPANTS"),
    )
    return {"9.3.1": inc, "9.3.2": exc, "9.3.3": wdl}


def _csr_full_text(csr_bytes: bytes) -> str:
    import fitz

    doc = fitz.open(stream=csr_bytes, filetype="pdf")
    try:
        return "\n".join(doc[i].get_text("text") or "" for i in range(doc.page_count))
    finally:
        doc.close()


def _section_between(full: str, start_pat: re.Pattern[str], stop_pats: list[re.Pattern[str]]) -> str:
    m = start_pat.search(full)
    if not m:
        return ""
    start = m.end()
    end = len(full)
    tail = full[start:]
    for sp in stop_pats:
        sm = sp.search(tail)
        if sm:
            end = min(end, start + sm.start())
    return full[start:end].strip()


def _csr_sections(csr_bytes: bytes) -> dict[str, str]:
    full = _csr_full_text(csr_bytes)
    m_inc = re.search(
        r"(?ims)INCLUSION CRITERIA\s*\n\s*(1\. Provision.+?)(?=EXCLUSION CRITERIA)", full
    )
    m_exc = re.search(
        r"(?ims)EXCLUSION CRITERIA\s*\n\s*(1\. Any female.+?)(?=9\.3\.3)", full
    )
    m_wdl = re.search(
        r"(?ims)WITHDRAWAL OF PATIENTS FROM THERAPY OR ASSESSMENT\s*\n"
        r"(.+?)\n9\.4\s*\n",
        full,
    )
    return {
        "9.3.1": (m_inc.group(1).strip() if m_inc else ""),
        "9.3.2": (m_exc.group(1).strip() if m_exc else ""),
        "9.3.3": (m_wdl.group(1).strip() if m_wdl else ""),
    }


def _numbered_items(text: str) -> dict[int, str]:
    items: dict[int, str] = {}
    if not text:
        return items
    for m in re.finditer(
        r"(?ms)^\s*(\d+)[.)]\s*(.+?)(?=^\s*\d+[.)]\s|\Z)", text.strip()
    ):
        items[int(m.group(1))] = ev.normalize_ws(m.group(2))
    return items


def _count_markers(text: str) -> dict[str, int]:
    t = text or ""
    return {
        "numbered": len(re.findall(r"(?m)^\s*\d+[.)]\s", t)),
        "lettered": len(re.findall(r"(?m)^\s*[a-z][.)]\s", t)),
        "bullets": len(re.findall(r"(?m)^\s*[•●▪−–-]\s", t)),
        "chars": len(t),
    }


def _compare_criteria(proto: str, csr: str) -> list[dict]:
    pi, ci = _numbered_items(proto), _numbered_items(csr)
    keys = sorted(set(pi) | set(ci))
    rows = []
    for k in keys:
        if k not in pi:
            status = "EXTRA_IN_CSR"
            overlap = None
        elif k not in ci:
            status = "MISSING_IN_CSR"
            overlap = 0.0
        else:
            status = ev.text_completeness(pi[k], ci[k])
            ta = {w for w in re.findall(r"[a-z0-9]{4,}", pi[k])}
            tb = {w for w in re.findall(r"[a-z0-9]{4,}", ci[k])}
            overlap = round(len(ta & tb) / max(1, len(ta)), 3) if ta else None
        rows.append(
            {
                "n": k,
                "status": status,
                "token_overlap": overlap,
                "protocol_preview": (pi.get(k) or "")[:200],
                "csr_preview": (ci.get(k) or "")[:200],
            }
        )
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("csr", type=Path, help="Rendered CSR PDF")
    ap.add_argument("--protocol", type=str, default=None)
    ap.add_argument("-o", "--out", type=Path, default=None)
    args = ap.parse_args()
    if not args.csr.is_file():
        raise SystemExit(f"CSR not found: {args.csr}")

    proto_path = _resolve_proto(args.protocol)
    proto_bytes = proto_path.read_bytes()
    csr_bytes = args.csr.read_bytes()

    proto = _proto_sections(proto_bytes)
    csr = _csr_sections(csr_bytes)

    report = {
        "csr_pdf": str(args.csr.resolve()),
        "protocol_pdf": str(proto_path.resolve()),
        "sections": [],
    }
    for key in ("9.3.1", "9.3.2", "9.3.3"):
        ptxt, ctxt = proto.get(key, ""), csr.get(key, "")
        report["sections"].append(
            {
                "subsection": key,
                "overall": ev.text_completeness(ptxt, ctxt),
                "protocol_stats": _count_markers(ptxt),
                "csr_stats": _count_markers(ctxt),
                "criteria": _compare_criteria(ptxt, ctxt)
                if key in ("9.3.1", "9.3.2")
                else [],
                "protocol_head": ptxt[:500],
                "csr_head": ctxt[:500],
            }
        )

    out = args.out or Path(__file__).parent / "SEC93_COMPARE_USER_CSR.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"Protocol: {proto_path.name}")
    print(f"CSR:      {args.csr.name}")
    print(f"Report:   {out}")
    print()
    for sec in report["sections"]:
        ps, cs = sec["protocol_stats"], sec["csr_stats"]
        print(
            f"{sec['subsection']}  overall={sec['overall']}  "
            f"proto nums={ps['numbered']} csr nums={cs['numbered']}  "
            f"proto chars={ps['chars']} csr chars={cs['chars']}"
        )
        if sec["criteria"]:
            miss = [r["n"] for r in sec["criteria"] if r["status"] == "MISSING_IN_CSR"]
            low = [r["n"] for r in sec["criteria"] if r["status"] not in ("FULL", "MISSING_IN_CSR")]
            if miss:
                print(f"  missing in CSR: {miss}")
            if low:
                print(f"  not full match: {low} -> {[(r['n'], r['status']) for r in sec['criteria'] if r['n'] in low]}")


if __name__ == "__main__":
    main()
