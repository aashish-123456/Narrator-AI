"""study_identity_gate.py — Gate 0 of CSR population (toolkit-integrated).

Before any section is populated, confirm that the protocol, SAP and TLF package describe the SAME
study. Generic: no study-specific vocabulary. Three independent signals per secondary document:

  S1 identifier  — the protocol's study identifiers (protocol number, short title, registry IDs)
                   occur in the document.
  S2 product     — the protocol's intervention name(s) occur in the document.
  S3 vocabulary  — overlap of distinctive clinical vocabulary (disease/intervention/endpoint words)
                   between the protocol and the document.

Verdict per document: PASS (S1, or S2 + S3 high), WARN (S3 moderate or only one weak signal),
FAIL (no identifier, no product, low vocabulary overlap, or a conflicting identifier/sponsor).

Integration note: text extraction uses fitz (PyMuPDF) — the tool's own reader — with a pdftotext
fallback, so it runs in the app runtime with no external binary. `assess_package(...)` is the
programmatic entry point the CSR build calls; the __main__ CLI is kept for ad-hoc checks.

CLI: python study_identity_gate.py --protocol p.pdf [--sap s.pdf] [--tlf t.pdf ...] [--out gate.json]
"""
import argparse, json, math, re, subprocess
from collections import Counter
from csr_exc import swallow

STOP = set("""a an the and or of to in on for with by at from as is are was were be been being this that these those
it its into than then there their such any all each other more most less least per not no nor only also may might will shall
should must can could would within between during after before over under up down out about above below both either neither
study trial patient patients subject subjects protocol analysis plan statistical table figure listing data section page version
date dated confidential sponsor investigator investigators site sites centre centres center centers group groups arm arms
treatment treatments baseline visit visits day days week weeks month months year years number n mean sd median range ci
total overall yes no none other others including include includes included based using used use following defined
primary secondary endpoint endpoints objective objectives safety efficacy adverse event events aes sae saes results result
clinical report appendix supplementary supplement methods method randomised randomized random informed consent ethics
committee regulatory approval monitoring quality assurance database case form crf ecrf""".split())


def _text_from_bytes(raw: bytes, pages=None) -> str:
    """Extract text from PDF bytes via fitz (preferred). Returns '' on failure."""
    if not raw:
        return ""
    try:
        import fitz
        doc = fitz.open(stream=raw, filetype="pdf")
        n = doc.page_count if pages is None else min(pages, doc.page_count)
        out = "\n".join(doc[i].get_text("text") or "" for i in range(n))
        doc.close()
        return out
    except Exception:
        return ""


def text(path, pages=None):
    """Text for a PDF path: fitz first (no external binary); pdftotext as a fallback."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
        t = _text_from_bytes(raw, pages=pages)
        if t.strip():
            return t
    except Exception as _csr_exc:
        swallow(_csr_exc, "study_identity_gate")
    try:
        args = ["pdftotext", "-layout"]
        if pages:
            args += ["-f", "1", "-l", str(pages)]
        return subprocess.run(args + [path, "-"], capture_output=True, text=True).stdout
    except Exception:
        return ""


ID_CTX = re.compile(r"(?:protocol(?:\s+number|\s+no\.?|\s+code)?|study\s+(?:protocol\s+)?(?:number|no\.?|code|id)|trial\s+code|trial\s+short\s+title|short\s+title|study\s+code)\s*[:#]?\s*([A-Z][A-Za-z0-9]*(?:[- ]?[A-Z0-9]+){0,4})", re.I)
REG = re.compile(r"\b(NCT\d{8}|DRKS\d{8}|ISRCTN\d{8}|EudraCT[: ]*\d{4}-\d{6}-\d{2}|\d{4}-\d{6}-\d{2}|CTRI/\d{4}/\d{2,3}/\d{5,6}|PACTR\d{12,16})\b")
SPONSOR = re.compile(r"\b([A-Z][A-Za-z&\.\- ]{2,40}?\s(?:Corporation|Corp\.?|Inc\.?|Ltd\.?|GmbH|AG|S\.A\.|plc|Pharmaceuticals?|Therapeutics|Biotech|Laboratories))\b")
TRADEMARK = re.compile(r"\b([A-Z][A-Za-z0-9\-]{1,30}(?:\s[A-Z][A-Za-z0-9\-]{1,20}){0,2})\s?(?:®|™)")


def identifiers(t):
    ids = set()
    for m in ID_CTX.finditer(t[:20000]):
        v = re.sub(r"\s+", "", m.group(1).strip())
        ctx = m.group(0).lower()
        has_digit = bool(re.search(r"\d", v)) and bool(re.search(r"[A-Za-z]", v)) and len(v) >= 5
        short_title = "short title" in ctx and re.fullmatch(r"[A-Z][A-Za-z]{2,}[IVX0-9]*", v) is not None
        if has_digit or short_title:
            ids.add(v.upper())
    ids |= {m.group(1).upper() for m in REG.finditer(t)}
    return ids


def sponsors(t):
    out = set()
    for m in SPONSOR.finditer(t[:15000]):
        s = re.sub(r"\s+", " ", m.group(1)).strip()
        s = re.sub(r"^(?:name\s+of\s+(?:the\s+)?sponsor|sponsor)\s+", "", s, flags=re.I).strip()
        if len(s) >= 3:
            out.add(s)
    return out


def products(t):
    """Intervention names: trademarked terms + acronyms defined next to device/drug words."""
    names = {m.group(1).strip() for m in TRADEMARK.finditer(t[:30000])}
    for m in re.finditer(r"\(([A-Z][A-Z0-9\- ]{2,15})\)", t[:30000]):
        ctx = t[max(0, m.start() - 120):m.start()].lower()
        if re.search(r"device|drug|product|laser|catheter|system|software|vaccine|tablet|injection|investigational", ctx):
            names.add(m.group(1).strip())
    return {n for n in names if len(n) >= 3}


try:
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS as _EN
    STOP |= set(_EN)
except Exception as _csr_exc:
    swallow(_csr_exc, "study_identity_gate")
STOP |= set("""required assessment criteria information medical serious follow-up disease investigational prior have which
reported performed recorded according described document documented considered condition conditions health participant
participants participation period periods time times rate rates level levels value values test tests standard routine""".split())


def vocab(t):
    words = re.findall(r"[a-zA-Z][a-zA-Z\-]{3,}", t.lower())
    return Counter(w for w in words if w not in STOP)


def key_terms(protocol_txt, k=40):
    head = vocab(protocol_txt[:25000]); full = vocab(protocol_txt)
    cand = {w: head[w] * math.log(1 + full[w]) for w in head if full[w] >= 3}
    return [w for w, _ in sorted(cand.items(), key=lambda x: -x[1])[:k]]


def norm_id(s):
    return re.sub(r"[^A-Z0-9]", "", s.upper())


ROMAN = {"I": "1", "II": "2", "III": "3", "IV": "4", "V": "5", "VI": "6"}


def id_variants(i):
    """CADLYII ↔ CADLY2 ↔ CADLY-II ↔ CADLY 2."""
    out = {i}
    m = re.fullmatch(r"([A-Za-z]{3,}?)[\s\-]?(I{1,3}|IV|VI?|\d)", i)
    if m:
        stem, suf = m.group(1), m.group(2).upper()
        num = ROMAN.get(suf, suf); rom = {v: k for k, v in ROMAN.items()}.get(num, suf)
        out |= {stem + num, stem + rom}
    return out


def id_in(i, doc_txt):
    for v in id_variants(i):
        rx = r"(?<![A-Za-z0-9])" + r"[\s\-]?".join(map(re.escape, re.findall(r"[A-Za-z]+|\d+", v))) + r"(?![A-Za-z0-9])"
        if re.search(rx, doc_txt, re.I):
            return True
    return False


def assess(protocol_txt, doc_txt, doc_head):
    p_ids = identifiers(protocol_txt)
    d_ids = identifiers(doc_head)
    s1 = sorted(i for i in p_ids if id_in(i, doc_txt))
    conflicting = sorted(i for i in d_ids if norm_id(i) not in {norm_id(x) for x in p_ids}
                         and not any(norm_id(i) in norm_id(x) or norm_id(x) in norm_id(i) for x in p_ids))
    p_prod = products(protocol_txt)
    s2 = sorted(n for n in p_prod if re.search(r"\b" + re.escape(n) + r"\b", doc_txt, re.I))
    dv = vocab(doc_txt)
    top = key_terms(protocol_txt)
    shared = [w for w in top if dv.get(w, 0) >= 2]
    s3 = len(shared) / max(1, len(top))
    p_sp, d_sp = sponsors(protocol_txt), sponsors(doc_head)
    sponsor_conflict = sorted(d_sp - p_sp) if d_sp and p_sp and not (d_sp & p_sp) else []
    if s1 or (s2 and s3 >= 0.35):
        verdict = "PASS"
    elif (s2 or s3 >= 0.35) and not sponsor_conflict:
        verdict = "WARN"
    else:
        verdict = "FAIL"
    return {"verdict": verdict, "identifier_matches": s1, "product_matches": s2,
            "vocabulary_overlap": round(s3, 2), "shared_terms": shared[:20],
            "protocol_identifiers": sorted(p_ids), "document_identifiers": sorted(d_ids)[:10],
            "conflicting_identifiers": conflicting[:10], "protocol_products": sorted(p_prod)[:10],
            "document_sponsors": sorted(d_sp)[:5], "sponsor_conflict": sponsor_conflict}


_GENERIC_ID = re.compile(
    r"^(ANALYSIS|TABLE|FIGURE|SECTION|APPENDIX|VERSION|PROTOCOL|STUDY|VISIT|PAGE|MODEL|ARM|GROUP|"
    r"COHORT|PART|STEP|PHASE|DOSE|DAY|WEEK|MONTH|YEAR)\d", re.I)


def rejection_note(doc_result: dict) -> str:
    """The reviewer-specified [DATA REQUIRED] rejection statement for a quarantined document. Uses a
    REAL conflicting identifier when one is present, else the conflicting sponsor, else an honest
    'different study' phrasing -- generic word+number false IDs (ANALYSIS15, TABLE12) are dropped."""
    kind = (doc_result.get("type") or "document").upper()
    ids = [i for i in (doc_result.get("conflicting_identifiers") or []) if not _GENERIC_ID.match(i)]
    sponsors_ = doc_result.get("sponsor_conflict") or doc_result.get("document_sponsors") or []
    pid = (doc_result.get("protocol_identifiers") or ["the protocol"])[0]
    if ids:
        belongs = f"study {ids[0]}"
    elif sponsors_:
        belongs = sponsors_[0]
    else:
        belongs = ("a different study (its identifiers, product and vocabulary do not match the "
                   "protocol)")
    return (f"[DATA REQUIRED - the supplied {kind} belongs to {belongs} and was rejected by the "
            f"study-identity gate; supply the {kind} for {pid}]")


def assess_package(protocol_bytes: bytes, documents: list) -> dict:
    """Programmatic entry point. `documents` = [{"type": "SAP"|"TLF", "name": str, "bytes": bytes}, ...].
    Returns {"protocol": {...}, "documents": {name: result}, "gate": PASS|WARN|FAIL}."""
    pt = _text_from_bytes(protocol_bytes)
    res = {"protocol": {"identifiers": sorted(identifiers(pt)), "sponsors": sorted(sponsors(pt)),
                        "products": sorted(products(pt))}, "documents": {}}
    for d in documents or []:
        raw = d.get("bytes")
        name = d.get("name") or d.get("type") or "document"
        dt = _text_from_bytes(raw)
        head = _text_from_bytes(raw, pages=3)
        r = assess(pt, dt, head)
        r["file"] = name
        r["type"] = d.get("type", "document")
        r["rejection_note"] = rejection_note(r) if r["verdict"] == "FAIL" else ""
        res["documents"][name] = r
    verdicts = [r["verdict"] for r in res["documents"].values()]
    res["gate"] = "FAIL" if "FAIL" in verdicts else "WARN" if "WARN" in verdicts else "PASS"
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--protocol", required=True)
    ap.add_argument("--sap")
    ap.add_argument("--tlf", action="append", default=[])
    ap.add_argument("--out")
    a = ap.parse_args()
    pt = text(a.protocol)
    res = {"protocol": {"file": a.protocol, "identifiers": sorted(identifiers(pt)),
                        "sponsors": sorted(sponsors(pt)), "products": sorted(products(pt))},
           "documents": {}}
    for kind, files in (("SAP", [a.sap] if a.sap else []), ("TLF", a.tlf)):
        for f in files:
            dt = text(f); head = text(f, pages=3)
            r = assess(pt, dt, head); r["file"] = f; r["type"] = kind
            r["rejection_note"] = rejection_note(r) if r["verdict"] == "FAIL" else ""
            res["documents"][f] = r
    res["gate"] = "FAIL" if any(r["verdict"] == "FAIL" for r in res["documents"].values()) else \
                  "WARN" if any(r["verdict"] == "WARN" for r in res["documents"].values()) else "PASS"
    print(json.dumps(res, indent=1, ensure_ascii=False))
    if a.out:
        json.dump(res, open(a.out, "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
