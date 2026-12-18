"""P2 amendment-reconciliation checks (deterministic ordering + effective-protocol only).

Clause-level supersession is intentionally NOT auto-applied (reviewer-flagged), so these tests
assert ordering, effective selection, the review caveat, and the §9.8.1 statement — not clause
mapping. Offline; fitz only for the real-PDF path.
"""

from __future__ import annotations

from csr_acceptance_harness.test_t01_t15 import TResult, PASS, FAIL

import csr_amendment_reconciler as AR


def _units():
    # deliberately out of chronological order
    return [
        {"kind": "version", "selector": "amendment 3.0", "label": "Amendment 3.0",
         "pages": (9, 12), "date_key": (2025, 1, 17), "protocol_number": "SYN-1024"},
        {"kind": "version", "selector": "version 1.0", "label": "Version 1.0",
         "pages": (1, 4), "date_key": (2023, 11, 3), "protocol_number": "SYN-1024"},
        {"kind": "version", "selector": "amendment 2.0", "label": "Amendment 2.0",
         "pages": (5, 8), "date_key": (2024, 6, 1), "protocol_number": "SYN-1024"},
    ]


def _multi_version_pdf():
    import fitz
    doc = fitz.open()

    def page(header):
        p = doc.new_page(width=612, height=792)
        p.insert_textbox(fitz.Rect(54, 54, 558, 738),
                         header + "\n\n" + ("Protocol body text. " * 40),
                         fontsize=10, fontname="helv")

    for hdr, n in (("Clinical Study Protocol\nProtocol Number: SYN-1024\nProtocol Version 1.0\n03 November 2023", 3),
                   ("Clinical Study Protocol\nProtocol Number: SYN-1024\nProtocol Amendment 2.0\n01 June 2024", 3),
                   ("Clinical Study Protocol\nProtocol Number: SYN-1024\nProtocol Amendment 3.0\n17 January 2025", 3)):
        for _ in range(n):
            page(hdr)
    b = doc.tobytes()
    doc.close()
    return b


# AR.1 — deterministic ordering + effective selection -----------------------------

def ar_ordering():
    r = TResult("P2.A1", "amendments ordered chronologically; latest is effective", PASS)
    rec = AR.reconcile_from_units(_units())
    if [v.label for v in rec.versions] == ["Version 1.0", "Amendment 2.0", "Amendment 3.0"]:
        r.validated.append("versions ordered earliest -> latest by issue date")
    else:
        r.verdict = FAIL; r.detail = f"order={[v.label for v in rec.versions]}"
    if rec.effective and rec.effective.label == "Amendment 3.0" and rec.effective.is_effective:
        r.validated.append("effective protocol = Amendment 3.0 (latest date)")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; effective={getattr(rec.effective,'label',None)}").strip("; ")
    if [v.label for v in rec.superseded] == ["Version 1.0", "Amendment 2.0"]:
        r.validated.append("superseded = all earlier versions")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; superseded={[v.label for v in rec.superseded]}").strip("; ")
    if any("NOT auto-applied" in n for n in rec.review_notes):
        r.validated.append("clause-level supersession explicitly left to reviewer (review note present)")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; missing clause caveat").strip("; ")
    return r


# AR.2 — single version -> not multi-version, no statement ------------------------

def ar_single():
    r = TResult("P2.A2", "single protocol version -> multi_version False, no amendment statement", PASS)
    rec = AR.reconcile_from_units([
        {"kind": "version", "selector": "version 1.0", "label": "Version 1.0",
         "pages": (1, 10), "date_key": (2024, 1, 1), "protocol_number": "SYN-1024"}])
    if not rec.multi_version and not rec.amendment_statement:
        r.validated.append("one version -> multi_version=False, amendment_statement empty")
    else:
        r.verdict = FAIL
        r.detail = f"multi={rec.multi_version} stmt={rec.amendment_statement!r}"
    return r


# AR.3 — real detection on a synthetic 3-version PDF ------------------------------

def ar_real_pdf():
    r = TResult("P2.A3", "reconcile(pdf): real version detection + §9.8.1 statement", PASS)
    rec = AR.reconcile(_multi_version_pdf())
    if rec.multi_version and [v.label for v in rec.versions] == ["Version 1.0", "Amendment 2.0", "Amendment 3.0"]:
        r.validated.append("3 versions detected from the PDF and ordered chronologically")
    else:
        r.verdict = FAIL
        r.detail = f"multi={rec.multi_version} versions={[v.label for v in rec.versions]}"
    if rec.effective and rec.effective.label == "Amendment 3.0":
        r.validated.append("effective = Amendment 3.0 (17 January 2025)")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; effective={getattr(rec.effective,'label',None)}").strip("; ")
    if rec.amendment_statement and "Amendment 3.0" in rec.amendment_statement:
        r.validated.append("authoritative §9.8.1 amendment statement generated")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; no statement").strip("; ")
    return r


# AR.4 — undated versions sort earliest; effective falls back to file order -------

def ar_undated():
    r = TResult("P2.A4", "undated versions: deterministic fallback (no crash, no fabrication)", PASS)
    rec = AR.reconcile_from_units([
        {"kind": "version", "selector": "version 1.0", "label": "Version 1.0", "pages": (1, 4)},
        {"kind": "version", "selector": "amendment 2.0", "label": "Amendment 2.0", "pages": (5, 8)}])
    if rec.multi_version and rec.effective is not None:
        r.validated.append(f"undated pair still reconciled; effective={rec.effective.label} (file-order fallback)")
    else:
        r.verdict = FAIL; r.detail = f"multi={rec.multi_version} effective={getattr(rec.effective,'label',None)}"
    if all(v.date == "" for v in rec.versions):
        r.validated.append("no dates fabricated when none were present")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; dates fabricated").strip("; ")
    return r


ALL_P2A = [ar_ordering, ar_single, ar_real_pdf, ar_undated]


def run_all():
    out = []
    for fn in ALL_P2A:
        try:
            out.append(fn())
        except Exception as e:
            import traceback
            out.append(TResult(fn.__name__, fn.__name__, FAIL,
                               detail=f"EXCEPTION {type(e).__name__}: {e}\n{traceback.format_exc()}"))
    return out
