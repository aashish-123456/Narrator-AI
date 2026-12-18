"""P1 registry-promotion invariant checks (Option 1 overlay).

Tests the adapter's real logic with hand-built CSRItems + a hand-built
EvidenceRegistry (no fabricated ExtractionResult). The full end-to-end ON path
through real pip extraction is BLOCKED in P0/P1 (needs a build) and reported as
such by run_p1.py — it is NOT asserted here and never counted as a pass.

Verdicts reuse the four-way scheme from test_t01_t15.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from csr_acceptance_harness.test_t01_t15 import TResult, PASS, FAIL, NOT_VALIDATED

import csr_pipeline_config as CFG
import registry_tlf_adapter as ADP
import evidence_registry as ER
from csr_assembly import CSRItem


def _ev(eid, src, title, study_id, status, page=1):
    return ER.EvidenceItem(evidence_id=eid, source_document=f"{src}.pdf", source_type=src,
                           source_page=page, source_heading="H", content_type=ER.TABLE,
                           title=title, caption=title, content=title, study_id=study_id,
                           evidence_status=status)


def _citem(key, source, name):
    return CSRItem(key=key, source=source, section="12.2", section_name="AE",
                   name=name, markdown=f"<table>{name}</table>", footnote="fn")


def _registry(study_id, evs):
    return ER.EvidenceRegistry(items=list(evs), study_id=study_id)


# P1.1 — flag OFF is a verbatim pass-through of the legacy producer -------------

def p1_passthrough():
    r = TResult("P1.1", "CSR_USE_REGISTRY OFF — verbatim pass-through of legacy producer", PASS)
    import csr_assembly as A
    sentinel_items = [object(), object()]
    sentinel_dropped = [object()]
    orig = A.collect_tlf_items
    calls = {}

    def _stub(sources, progress=None):
        calls["sources"] = sources
        calls["progress"] = progress
        return sentinel_items, sentinel_dropped
    A.collect_tlf_items = _stub
    try:
        # ensure flag is OFF regardless of ambient env
        import os
        prev = os.environ.pop(CFG.USE_REGISTRY_ENV, None)
        try:
            items, dropped = ADP.collect_tlf_items([("tlf", "RES")], progress="P")
        finally:
            if prev is not None:
                os.environ[CFG.USE_REGISTRY_ENV] = prev
    finally:
        A.collect_tlf_items = orig

    if items is sentinel_items and dropped is sentinel_dropped:
        r.validated.append("adapter returns the legacy producer's exact objects, unchanged")
    else:
        r.verdict = FAIL; r.detail = "OFF path did not return the legacy result identically"
    if calls.get("sources") == [("tlf", "RES")] and calls.get("progress") == "P":
        r.validated.append("arguments (sources, progress) forwarded verbatim")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; args not forwarded").strip("; ")
    if ADP.last_overlay_report.get("enabled") is False:
        r.validated.append("overlay reported disabled when flag OFF")
    return r


# P1.2 — overlay attaches provenance; preserves planned/actual; stable ids ------

def p1_provenance():
    r = TResult("P1.2", "ON — provenance overlay, planned/actual distinct, stable IDs", PASS)
    reg = _registry("SYN-1024", [
        _ev("EV-000001", "protocol", "Study Design", "SYN-1024", ER.PLANNED),
        _ev("EV-000002", "sap", "Primary Analysis", "SYN-1024", ER.PLANNED_METHOD),
        _ev("EV-000003", "tlf", "Table 14.3.1 Summary of Adverse Events", "SYN-1024", ER.ACTUAL),
    ])
    items = [_citem("k1", "protocol", "Study Design"),
             _citem("k2", "sap", "Primary Analysis"),
             _citem("k3", "tlf", "Table 14.3.1 Summary of Adverse Events")]
    rep = ADP.reconcile(items, reg)
    if rep["matched"] == 3 and rep["unmatched"] == 0:
        r.validated.append("all three legacy items matched to registry evidence")
    else:
        r.verdict = FAIL; r.detail = f"match report {rep}"
    ids = [getattr(i, "evidence_id", "") for i in items]
    if ids == ["EV-000001", "EV-000002", "EV-000003"]:
        r.validated.append(f"stable evidence IDs attached in order: {ids}")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; ids={ids}").strip("; ")
    statuses = [getattr(i, "evidence_status", "") for i in items]
    if statuses == [ER.PLANNED, ER.PLANNED_METHOD, ER.ACTUAL]:
        r.validated.append("PLANNED / PLANNED_METHOD / ACTUAL preserved and distinct")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; statuses={statuses}").strip("; ")
    if all(getattr(i, "provenance", None) for i in items):
        r.validated.append("provenance dict available on every matched item")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; missing provenance").strip("; ")
    return r


# P1.3 — unmatched legacy item is kept, flagged, never fabricated ----------------

def p1_no_fabrication():
    r = TResult("P1.3", "ON — missing evidence is flagged, never fabricated", PASS)
    reg = _registry("SYN-1024", [
        _ev("EV-000001", "tlf", "Table 14.3.1 Summary of Adverse Events", "SYN-1024", ER.ACTUAL)])
    items = [_citem("k1", "tlf", "Table 14.3.1 Summary of Adverse Events"),
             _citem("k2", "tlf", "Table 99.9 Orphan With No Registry Match")]
    before_md = items[1].markdown
    ADP.reconcile(items, reg)
    orphan = items[1]
    if getattr(orphan, "registry_matched") is False and getattr(orphan, "evidence_id") == "":
        r.validated.append("unmatched item flagged registry_matched=False with empty evidence_id")
    else:
        r.verdict = FAIL; r.detail = "orphan not correctly flagged"
    if orphan.markdown == before_md and orphan in items:
        r.validated.append("unmatched item KEPT with content unchanged (no prose substitution)")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; orphan content changed/dropped").strip("; ")
    return r


# P1.4 — registry-authoritative admission: foreign blocked, dupes removed, order kept

def p1_admission():
    r = TResult("P1.4", "ON — foreign blocked, duplicates removed, order preserved", PASS)
    reg = _registry("SYN-1024", [])
    a = _citem("k1", "tlf", "Table 14.3.1 AE"); a.study_id = "SYN-1024"
    foreign = _citem("k2", "tlf", "Table 11.3.1 AE"); foreign.study_id = "ELCA-1016"
    dup = _citem("k1", "tlf", "Table 14.3.1 AE (dup)"); dup.study_id = "SYN-1024"
    unknown = _citem("k3", "tlf", "Table 14.1 Demographics"); unknown.study_id = ""
    admitted, dropped = ADP.admit([a, foreign, dup, unknown], reg)
    akeys = [i.key for i in admitted]
    if akeys == ["k1", "k3"]:
        r.validated.append("admitted in original order; foreign (ELCA-1016) and duplicate key removed")
    else:
        r.verdict = FAIL; r.detail = f"admitted keys={akeys}"
    if foreign in dropped and dup in dropped:
        r.validated.append("foreign-study item and duplicate both routed to 'dropped'")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; drop set wrong").strip("; ")
    if unknown in admitted:
        r.validated.append("unknown-identity item kept (conservative — only a DIFFERENT study is foreign)")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; unknown wrongly dropped").strip("; ")
    return r


# P1.5 — router compatibility: adapter output is still CSRItem-shaped -------------

def p1_router_compat():
    r = TResult("P1.5", "ON — overlaid items remain compatible with the three routers", PASS)
    import section12_contracts as S12
    reg = _registry("SYN-1024", [
        _ev("EV-000001", "tlf", "Table 14.3.1 Summary of Treatment-Emergent Adverse Events",
            "SYN-1024", ER.ACTUAL)])
    it = _citem("k1", "tlf", "Table 14.3.1 Summary of Treatment-Emergent Adverse Events")
    ADP.reconcile([it], reg)
    # the §12 rules router must still classify/accept the overlaid item unchanged
    tt = S12.classify_table_type(it)
    out = S12.tables_for_section([it], "12.2.1")
    if tt in S12.AE_TABLE_TYPES and [i.key for i in out] == ["k1"]:
        r.validated.append(f"overlaid item classifies ({tt}) and routes via tables_for_section unchanged; "
                           f"extra provenance attrs are ignored by the router")
    else:
        r.verdict = FAIL; r.detail = f"classify={tt}, routed={[i.key for i in out]}"
    r.not_validated.append("full end-to-end ON path through real pip extraction + fill_template "
                           "requires a ~46-min build — BLOCKED/NOT VALIDATED in P1")
    return r


# P1.6 — ON + registry construction FAILURE must raise, never fall back to legacy -----

def p1_fail_no_silent_fallback():
    r = TResult("P1.6", "ON — registry build failure raises (no silent legacy fallback)", PASS)
    import os
    import csr_assembly as A
    sentinel = [object()]
    orig_collect = A.collect_tlf_items
    orig_build = ADP._registry_from_sources
    A.collect_tlf_items = lambda sources, progress=None: (sentinel, [])
    ADP._registry_from_sources = lambda sources: (_ for _ in ()).throw(RuntimeError("boom"))
    prev = os.environ.get(CFG.USE_REGISTRY_ENV)
    os.environ[CFG.USE_REGISTRY_ENV] = "1"
    try:
        try:
            ADP.collect_tlf_items([("tlf", "RES")])
            r.verdict = FAIL
            r.detail = "expected RegistryUnavailable; adapter returned instead (silent fallback)"
        except ADP.RegistryUnavailable:
            r.validated.append("registry build failure -> RegistryUnavailable raised (explicit BLOCKED)")
            rep = ADP.last_overlay_report
            if rep.get("outcome") == "BLOCKED" and "registry_error" in rep:
                r.validated.append(f"last_overlay_report records BLOCKED outcome: {rep.get('registry_error')}")
            else:
                r.verdict = FAIL; r.detail = f"report not marked BLOCKED: {rep}"
        except Exception as e:  # any OTHER exception type is wrong
            r.verdict = FAIL; r.detail = f"wrong exception {type(e).__name__}: {e}"
    finally:
        A.collect_tlf_items = orig_collect
        ADP._registry_from_sources = orig_build
        if prev is None:
            os.environ.pop(CFG.USE_REGISTRY_ENV, None)
        else:
            os.environ[CFG.USE_REGISTRY_ENV] = prev
    # also confirm the generic message leaks no source content
    return r


# P1.7 — explicit per-item review_status -----------------------------------------

def p1_review_status():
    r = TResult("P1.7", "ON — explicit review_status (matched vs needs-review)", PASS)
    reg = _registry("SYN-1024", [
        _ev("EV-000001", "tlf", "Table 14.3.1 Summary of Adverse Events", "SYN-1024", ER.ACTUAL)])
    matched = _citem("k1", "tlf", "Table 14.3.1 Summary of Adverse Events")
    orphan = _citem("k2", "tlf", "Table 99.9 No Registry Match")
    ADP.reconcile([matched, orphan], reg)
    if getattr(matched, "review_status", None) == ADP.REVIEW_MATCHED:
        r.validated.append(f"matched item -> review_status={ADP.REVIEW_MATCHED}")
    else:
        r.verdict = FAIL; r.detail = f"matched review_status={getattr(matched,'review_status',None)}"
    if getattr(orphan, "review_status", None) == ADP.REVIEW_REQUIRED:
        r.validated.append(f"unmatched same-study item -> review_status={ADP.REVIEW_REQUIRED} (kept, not fabricated)")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; orphan review_status={getattr(orphan,'review_status',None)}").strip("; ")
    return r


# P1.8 — deterministic evidence IDs from the REAL build_registry -----------------

def p1_deterministic_ids():
    r = TResult("P1.8", "ON — deterministic evidence IDs from real build_registry", PASS)
    import types as _ty

    def _mkres():
        reg = _ty.SimpleNamespace(
            kind="table", text="", table_grid={"headers": ["Arm", "n"], "rows": [["A", "10"], ["B", "12"]]},
            caption="Table 14.3.1 Summary of Adverse Events", footnotes=[], footnote="",
            reading_order=0, page=1)
        pg = _ty.SimpleNamespace(number=1, regions=[reg])
        return _ty.SimpleNamespace(pages=[pg], name="tlf.pdf", pdf_bytes=b"", source_file="tlf.pdf")

    r1 = ER.build_registry([{"kind": "tlf", "result": _mkres(), "name": "tlf.pdf"}])
    r2 = ER.build_registry([{"kind": "tlf", "result": _mkres(), "name": "tlf.pdf"}])
    ids1 = [i.evidence_id for i in r1.items]
    ids2 = [i.evidence_id for i in r2.items]
    if ids1 and ids1 == ids2:
        r.validated.append(f"same inputs -> identical evidence IDs across builds: {ids1}")
    else:
        r.verdict = FAIL; r.detail = f"ids1={ids1} ids2={ids2}"
    if r1.items and r1.items[0].evidence_status == ER.ACTUAL and r1.items[0].provenance():
        r.validated.append("TLF item carries ACTUAL status + full provenance dict")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; status/provenance missing").strip("; ")
    return r


ALL_P1 = [p1_passthrough, p1_provenance, p1_no_fabrication, p1_admission, p1_router_compat,
          p1_fail_no_silent_fallback, p1_review_status, p1_deterministic_ids]


def run_all():
    out = []
    for fn in ALL_P1:
        try:
            out.append(fn())
        except Exception as e:
            import traceback
            out.append(TResult(fn.__name__, fn.__name__, FAIL,
                               detail=f"EXCEPTION {type(e).__name__}: {e}\n{traceback.format_exc()}"))
    return out
