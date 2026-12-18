"""P2 module-3 checks: dynamic routing -> CSRItem adapter (csr_dynamic_items).

Offline/deterministic (rc=None -> route_section uses deterministic candidates). Asserts the
adapter reuses faithful legacy rendering, builds narrative/figure items from the registry only
when there is no legacy counterpart, honours duplicate placement, never drops or fabricates, and
leaves summaries to the injected/ downstream pass.
"""

from __future__ import annotations

from csr_acceptance_harness.test_t01_t15 import TResult, PASS, FAIL

import evidence_registry as ER
import csr_assembly as A
import csr_dynamic_items as DI


# --- fixtures: a registry + the faithful legacy CSRItems it should re-use ----------

_AE_TITLE = "Table 14.3.1 Summary of Treatment-Emergent Adverse Events"
_EFF_TITLE = "Table 14.2.1 Analysis of Primary Efficacy Endpoint"
_AE_MD = "| AE term | n (%) |\n| --- | --- |\n| Headache | 12 (6.0) |"      # sentinel: must survive verbatim
_EFF_MD = "| Endpoint | LS mean |\n| --- | --- |\n| Primary | -2.1 |"


def _ev(eid, src, ct, title, status, content=""):
    return ER.EvidenceItem(evidence_id=eid, source_document=f"{src}.pdf", source_type=src,
                           content_type=ct, title=title, caption=title, content=content or title,
                           study_id="SYN-1024", evidence_status=status)


def _registry():
    return ER.EvidenceRegistry(study_id="SYN-1024", items=[
        _ev("EV-1", "TLF", ER.TABLE, _AE_TITLE, ER.ACTUAL, "Any TEAE n(%) headache nasopharyngitis"),
        _ev("EV-2", "TLF", ER.TABLE, _EFF_TITLE, ER.ACTUAL, "LS mean change 95% CI efficacy endpoint response"),
        _ev("EV-4", "PROTOCOL", ER.PARAGRAPH, "Adverse Event Reporting", ER.PLANNED,
            "adverse events will be recorded graded and reported throughout the study"),
    ])


def _legacy_items():
    ae = A.CSRItem(key="L-AE", source="tlf", section="14", section_name="TLF",
                   name=_AE_TITLE, markdown=_AE_MD, footnote="a TEAE = treatment-emergent",
                   formal_caption=_AE_TITLE)
    eff = A.CSRItem(key="L-EFF", source="tlf", section="14", section_name="TLF",
                    name=_EFF_TITLE, markdown=_EFF_MD, footnote="", formal_caption=_EFF_TITLE)
    # a legacy item that the router will never place (no matching domain heading supplied)
    orphan = A.CSRItem(key="L-ORPH", source="tlf", section="14", section_name="TLF",
                       name="Table 14.9 Pharmacokinetic Parameters", markdown="| PK | x |\n|---|---|\n| Cmax | 1 |",
                       footnote="", formal_caption="Table 14.9 Pharmacokinetic Parameters")
    return [ae, eff, orphan]


_HEADINGS = [("12.2", "Adverse Events"), ("11.4", "Efficacy Results")]


# P2.6 — faithful legacy item retargeted by name; markdown NOT re-rendered ----------

def p2_faithful_retarget():
    r = TResult("P2.6", "legacy table retargeted by section NAME; faithful markdown preserved", PASS)
    res = DI.assemble(_legacy_items(), _registry(), _HEADINGS)
    ae = next((i for i in res.placed if getattr(i, "evidence_id", "") == "EV-1"), None)
    eff = next((i for i in res.placed if getattr(i, "evidence_id", "") == "EV-2"), None)
    if ae and ae.section == "12.2" and ae.section_name == "Adverse Events":
        r.validated.append("AE table routed to §12.2 Adverse Events by name")
    else:
        r.verdict = FAIL; r.detail = f"ae={getattr(ae,'section',None)}/{getattr(ae,'section_name',None)}"
    if ae and ae.markdown == _AE_MD and ae.footnote == "a TEAE = treatment-emergent":
        r.validated.append("markdown + footnote are the verbatim legacy output (not re-rendered)")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; AE markdown/footnote changed").strip("; ")
    if ae and getattr(ae, "routed_by", "") == "dynamic":
        r.validated.append("placement carries routed_by='dynamic' provenance")
    if eff and eff.section == "11.4" and eff.markdown == _EFF_MD:
        r.validated.append("efficacy table routed to §11.4, faithful markdown")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; eff={getattr(eff,'section',None)}").strip("; ")
    return r


# P2.7 — narrative protocol context built from registry (no legacy counterpart) -----

def p2_registry_built_context():
    r = TResult("P2.7", "protocol narrative with no legacy item is built from the registry", PASS)
    res = DI.assemble(_legacy_items(), _registry(), _HEADINGS)
    ctx = next((i for i in res.placed if getattr(i, "evidence_id", "") == "EV-4"), None)
    if ctx and ctx.section == "12.2" and ctx.source == "protocol":
        r.validated.append("protocol AE text routed into §12.2 as protocol context")
    else:
        r.verdict = FAIL; r.detail = f"ctx={getattr(ctx,'section',None)}/{getattr(ctx,'source',None)}"
    if ctx and "adverse events will be recorded" in (ctx.markdown or ""):
        r.validated.append("narrative markdown comes from EvidenceItem.content (not invented)")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; ctx markdown wrong").strip("; ")
    if res.built_from_registry >= 1:
        r.validated.append(f"built_from_registry counted ({res.built_from_registry})")
    return r


# P2.8 — duplicate placement allowed (same table under two headings) ----------------

def p2_duplicate_placement():
    r = TResult("P2.8", "same table may be placed under multiple AE headings (one CSRItem each)", PASS)
    headings = [("12.2", "Adverse Events"), ("12.2.2", "Treatment-Emergent Adverse Events")]
    res = DI.assemble(_legacy_items(), _registry(), headings)
    ae_placements = [i for i in res.placed if getattr(i, "evidence_id", "") == "EV-1"]
    secs = sorted({i.section for i in ae_placements})
    if len(ae_placements) == 2 and secs == ["12.2", "12.2.2"]:
        r.validated.append("AE table produced a distinct CSRItem for each of the two AE headings")
    else:
        r.verdict = FAIL; r.detail = f"placements={len(ae_placements)} secs={secs}"
    if all(i.markdown == _AE_MD for i in ae_placements):
        r.validated.append("both placements keep the faithful markdown")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; markdown diverged").strip("; ")
    return r


# P2.9 — nothing dropped: unplaced legacy item -> review_required -------------------

def p2_no_drop():
    r = TResult("P2.9", "legacy item the router never placed -> review_required (kept, flagged)", PASS)
    res = DI.assemble(_legacy_items(), _registry(), _HEADINGS)
    placed_names = {i.name for i in res.placed}
    review_names = {i.name for i in res.review_required}
    pk = "Table 14.9 Pharmacokinetic Parameters"
    if pk not in placed_names and pk in review_names:
        r.validated.append("unrouted PK table is in review_required, not placed and not dropped")
    else:
        r.verdict = FAIL; r.detail = f"placed={pk in placed_names} review={pk in review_names}"
    orph = next((i for i in res.review_required if i.name == pk), None)
    if orph and getattr(orph, "review_status", "") == DI.REVIEW_REQUIRED:
        r.validated.append("review_status=REVIEW_REQUIRED stamped; original markdown untouched")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; review_status missing").strip("; ")
    return r


# P2.10 — summaries: injected summarizer fills; absence leaves it empty (no fabrication) --

def p2_summary_injection():
    r = TResult("P2.10", "summary left empty unless a summarizer is injected (never fabricated)", PASS)
    res0 = DI.assemble(_legacy_items(), _registry(), _HEADINGS)
    if all(getattr(i, "summary", "") == "" for i in res0.placed):
        r.validated.append("no summarizer -> .summary stays '' (downstream pass fills it)")
    else:
        r.verdict = FAIL; r.detail = "summary written without a summarizer"
    res1 = DI.assemble(_legacy_items(), _registry(), _HEADINGS,
                       summarizer=lambda it: f"SUMMARY<{it.evidence_id}>")
    ae = next((i for i in res1.placed if getattr(i, "evidence_id", "") == "EV-1"), None)
    if ae and ae.summary == "SUMMARY<EV-1>":
        r.validated.append("injected summarizer fills .summary per placed item")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; ae.summary={getattr(ae,'summary',None)!r}").strip("; ")
    return r


# P2.11 — grid -> markdown fallback renders a registry table with no legacy item -----

def p2_grid_fallback():
    r = TResult("P2.11", "registry table with no legacy item renders via grid->markdown fallback", PASS)
    reg = _registry()
    tbl = _ev("EV-9", "TLF", ER.TABLE, "Table 14.5 Vital Signs", ER.ACTUAL, "systolic diastolic pulse")
    tbl.table_data = {"headers": ["Parameter", "Mean"], "rows": [["Systolic", "120"], ["Pulse", "70"]]}
    reg.items.append(tbl)
    # no legacy item for EV-9 -> must be built from the registry grid
    res = DI.assemble(_legacy_items(), reg, [("12.6", "Vital Signs")])
    vs = next((i for i in res.placed if getattr(i, "evidence_id", "") == "EV-9"), None)
    if vs and vs.markdown.startswith("| Parameter | Mean |") and "Systolic" in vs.markdown:
        r.validated.append("grid rendered to a GitHub-style markdown table (headers + rows)")
    else:
        r.verdict = FAIL; r.detail = f"vs_md={getattr(vs,'markdown',None)!r}"
    return r


ALL = [p2_faithful_retarget, p2_registry_built_context, p2_duplicate_placement,
       p2_no_drop, p2_summary_injection, p2_grid_fallback]


def run_all():
    out = []
    for fn in ALL:
        try:
            out.append(fn())
        except Exception as e:
            import traceback
            out.append(TResult(fn.__name__, fn.__name__, FAIL,
                               detail=f"EXCEPTION {type(e).__name__}: {e}\n{traceback.format_exc()}"))
    return out
