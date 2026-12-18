"""P2 dynamic-router invariant checks (offline; LLM mocked or unavailable).

Exercises csr_dynamic_router over a hand-built EvidenceRegistry. The GPT-OSS path is either
unavailable (graceful degradation) or mocked; the full end-to-end build is out of scope here.
Verdicts reuse the four-way scheme from test_t01_t15.
"""

from __future__ import annotations

from csr_acceptance_harness.test_t01_t15 import TResult, PASS, FAIL, NOT_VALIDATED

import evidence_registry as ER
import csr_dynamic_router as R


def _ev(eid, src, ct, title, status, content=""):
    return ER.EvidenceItem(evidence_id=eid, source_document=f"{src}.pdf", source_type=src,
                           content_type=ct, title=title, caption=title, content=content or title,
                           study_id="SYN-1024", evidence_status=status)


def _registry():
    return ER.EvidenceRegistry(study_id="SYN-1024", items=[
        _ev("EV-1", "TLF", ER.TABLE, "Table 14.3.1 Summary of Treatment-Emergent Adverse Events",
            ER.ACTUAL, "Any TEAE n(%) 120 (60.0) headache nasopharyngitis"),
        _ev("EV-2", "TLF", ER.TABLE, "Table 14.2.1 Analysis of Primary Efficacy Endpoint",
            ER.ACTUAL, "LS mean change from baseline 95% CI efficacy endpoint response"),
        _ev("EV-3", "TLF", ER.FIGURE, "Figure 14.2.1 Kaplan-Meier Plot of Response",
            ER.ACTUAL, "kaplan meier efficacy response over time"),
        _ev("EV-4", "PROTOCOL", ER.PARAGRAPH, "Adverse Event Reporting",
            ER.PLANNED, "adverse events will be recorded graded and reported"),
    ])


# P2.1 — registry -> profiles (figures typed, snippet populated, id map) ----------

def p2_profiles():
    r = TResult("P2.1", "registry -> router profiles (figure typed, snippet populated)", PASS)
    profiles, id2obj = R.profiles_from_registry(_registry())
    by = {p["evidence_id"]: p for p in profiles}
    if all(by[e]["snippet"] for e in ("EV-1", "EV-2", "EV-4")):
        r.validated.append("snippet populated from EvidenceItem.content alias")
    else:
        r.verdict = FAIL; r.detail = "snippet empty for some items"
    if by["EV-3"]["artifact_type"] == "FIGURE":
        r.validated.append("FIGURE item typed as FIGURE (figure_id alias worked)")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; EV-3 type={by['EV-3']['artifact_type']}").strip("; ")
    if id2obj.get("EV-1") is not None and getattr(id2obj["EV-1"], "evidence_id", "") == "EV-1":
        r.validated.append("evidence_id -> object map resolves to the original item")
    else:
        r.verdict = FAIL; r.detail = (r.detail + "; id2obj broken").strip("; ")
    return r


# P2.2 — section-name-driven routing (offline/deterministic) ----------------------

def p2_name_driven():
    r = TResult("P2.2", "section-NAME drives routing; right domain to right section", PASS)
    out = R.route_all([("12.2", "Adverse Events"), ("11.4", "Efficacy Results")], _registry())
    ae = out["12.2"]; eff = out["11.4"]
    ae_ids = [getattr(o, "evidence_id", "") for o in ae.all_placed()]
    eff_ids = [getattr(o, "evidence_id", "") for o in eff.all_placed()]
    if "EV-1" in ae_ids and "EV-4" in ae_ids and "EV-2" not in ae_ids:
        r.validated.append("§12.2 Adverse Events <- AE table + protocol AE text; efficacy excluded")
    else:
        r.verdict = FAIL; r.detail = f"§12.2 placed={ae_ids}"
    if "EV-2" in eff_ids and "EV-1" not in eff_ids:
        r.validated.append("§11.4 Efficacy Results <- efficacy table; AE table excluded")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; §11.4 placed={eff_ids}").strip("; ")
    return r


# P2.3 — HARD cross-family veto the LLM cannot override ---------------------------

def p2_hard_veto():
    r = TResult("P2.3", "forbidden-domain veto overrides any routing decision", PASS)
    # Force route_section to (wrongly) place the AE table under an efficacy heading, then assert
    # route_heading vetoes it via the contract forbidden-domain guard.
    import evidence_router as er
    reg = _registry()
    profiles, id2obj = R.profiles_from_registry(reg)
    orig = er.route_section

    class _Res:
        def __init__(self):
            self.heading = "Efficacy Results"; self.routing_status = "PASS"
            self.reasoning_available = True; self.candidate_count = 1
            self.missing_expected_evidence = []
            self.tlf_tables = [{"evidence_id": "EV-1", "title": "AE table"}]  # WRONG on purpose
            self.figures = []; self.listings = []
            self.protocol_evidence = []; self.sap_evidence = []
    er.route_section = lambda *a, **k: _Res()
    try:
        hr = R.route_heading("11.4", "Efficacy Results", profiles, id2obj)
    finally:
        er.route_section = orig
    placed = [getattr(o, "evidence_id", "") for o in hr.all_placed()]
    vetoed = [v["evidence_id"] for v in hr.vetoed]
    if "EV-1" not in placed and "EV-1" in vetoed:
        r.validated.append("LLM placement of an AE table into §11.4 was VETOED (forbidden domain 'ae')")
    else:
        r.verdict = FAIL; r.detail = f"placed={placed} vetoed={vetoed}"
    if hr.review_required:
        r.validated.append("heading flagged review_required after a veto")
    return r


# P2.4 — no fabrication: empty heading -> review, no placements -------------------

def p2_no_fabrication():
    r = TResult("P2.4", "heading with no matching evidence -> REVIEW_REQUIRED, no placements", PASS)
    out = R.route_all([("10.2", "Protocol Deviations")], _registry())
    hr = out["10.2"]
    if not hr.all_placed() and hr.review_required:
        r.validated.append("no deviation evidence -> nothing placed, review_required=True (no fabrication)")
    else:
        r.verdict = FAIL
        r.detail = f"placed={[getattr(o,'evidence_id','') for o in hr.all_placed()]} review={hr.review_required}"
    return r


# P2.5 — LLM-first path (mocked reasoning client) ---------------------------------

def p2_llm_first():
    r = TResult("P2.5", "LLM-first decision honoured (mocked GPT-OSS), guardrail still applies", PASS)
    reg = _registry()
    profiles, id2obj = R.profiles_from_registry(reg)

    class _RC:
        model = "mock"
        def available(self):
            return True
        def route_evidence(self, heading, contract, candidates):
            # LLM assigns the efficacy table PRIMARY and (wrongly) the AE table PRIMARY too
            return {"routes": [{"evidence_id": "EV-2", "role": "PRIMARY", "confidence": 0.9,
                                "reason": "efficacy endpoint"},
                               {"evidence_id": "EV-1", "role": "PRIMARY", "confidence": 0.8,
                                "reason": "mis-routed AE"}],
                    "missing_expected": []}

    hr = R.route_heading("11.4", "Efficacy Results", profiles, id2obj, rc=_RC())
    placed = [getattr(o, "evidence_id", "") for o in hr.all_placed()]
    vetoed = [v["evidence_id"] for v in hr.vetoed]
    if hr.reasoning_available and "EV-2" in placed:
        r.validated.append("LLM PRIMARY efficacy table placed (reasoning_available=True)")
    else:
        r.verdict = FAIL; r.detail = f"reasoning={hr.reasoning_available} placed={placed}"
    if "EV-1" in vetoed and "EV-1" not in placed:
        r.validated.append("LLM's mis-routed AE table into §11.4 still VETOED by the hard guard")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; vetoed={vetoed}").strip("; ")
    return r


ALL_P2 = [p2_profiles, p2_name_driven, p2_hard_veto, p2_no_fabrication, p2_llm_first]


def run_all():
    out = []
    for fn in ALL_P2:
        try:
            out.append(fn())
        except Exception as e:
            import traceback
            out.append(TResult(fn.__name__, fn.__name__, FAIL,
                               detail=f"EXCEPTION {type(e).__name__}: {e}\n{traceback.format_exc()}"))
    return out
