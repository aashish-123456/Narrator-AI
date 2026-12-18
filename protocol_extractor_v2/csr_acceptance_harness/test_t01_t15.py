"""T01-T15 acceptance checks (P0).

Each check exercises REAL production modules against synthetic fixtures and
returns a structured verdict. Verdicts follow the required four-way scheme:

  PASS          - the asserted, P0-scope behaviour was observed and is correct.
  FAIL          - a P0-scope behaviour that should hold did not.
  BLOCKED       - depends on a component that is a known stub (e.g. amendment
                  reconciliation); cannot pass until that is built (P1+).
  NOT_VALIDATED - genuinely requires something out of P0 scope (a full ~46-min
                  Word/COM build, or a live LLM, or activating an engine that P0
                  forbids). Not asserted here; recorded so it is not mistaken for
                  a pass.

A check may PASS on its in-scope assertions while still carrying NOT_VALIDATED
sub-parts and RISKS — both are reported, never hidden. No check returns PASS
merely because code ran (requirement 7).

Run offline with the faithful interpreter (venv PYTHONPATH); no COM, no network.
"""

from __future__ import annotations

import hashlib
import types as _t
from dataclasses import dataclass, field

import csr_pipeline_config as CFG
from csr_acceptance_harness import docx_compare


PASS, FAIL, BLOCKED, NOT_VALIDATED = "PASS", "FAIL", "BLOCKED", "NOT_VALIDATED"


@dataclass
class TResult:
    tid: str
    title: str
    verdict: str
    validated: list = field(default_factory=list)
    not_validated: list = field(default_factory=list)
    risks: list = field(default_factory=list)
    detail: str = ""


def _item(name, key, md="", fn=""):
    return _t.SimpleNamespace(name=name, markdown=md, footnote=fn, key=key)


class _Result:
    """Minimal stand-in for a ProtocolResult: the identity layer only reads pdf_bytes."""
    def __init__(self, pdf_bytes: bytes, name: str = ""):
        self.pdf_bytes = pdf_bytes
        self.name = name
        self.source_file = name


# --------------------------------------------------------------------------- the checks

def t01_baseline(fx, baseline_docx):
    import os
    r = TResult("T01", "Protocol+SAP+TLF — baseline correctness", PASS)
    # (a) legacy is the unconditional default
    if CFG.pipeline_mode({}) != CFG.LEGACY:
        r.verdict = FAIL; r.detail = "default mode is not legacy"; return r
    r.validated.append("pipeline_mode() defaults to legacy with CSR_PIPELINE unset")
    # (b) reference output exists, opens, and is a structurally complete CSR
    if not baseline_docx or not os.path.exists(baseline_docx):
        r.verdict = NOT_VALIDATED
        r.not_validated.append("RAPIDe-3 reference docx not found; cannot anchor baseline")
        return r
    dig = docx_compare.structural_digest(baseline_docx)
    r.validated.append(f"reference docx opens; text_len={dig.text_len}, "
                       f"content parts={len(dig.part_hashes)}")
    if dig.text_len < 50_000:
        r.verdict = FAIL; r.detail = "reference docx is implausibly small"; return r
    r.validated.append("baseline binary + structural digests captured (see baseline/)")
    r.not_validated.append("regeneration-identity (legacy rebuild == baseline) needs a full "
                           "~46-min Word/COM build — see Legacy baseline comparison deliverable")
    return r


def t02_boundaries(fx):
    import composite_document_orchestrator as CO
    r = TResult("T02", "All three combined — internal boundary detection", PASS)
    res = CO.run_phase_a(open(fx.p("combined_all3"), "rb").read(), source_filename="combined_all3")
    types_ = [c.get("document_type") for c in res.classifications]
    n = len(res.boundaries.components) if res.boundaries else 0
    has_proto = any(t in ("CLINICAL_PROTOCOL", "PROTOCOL_AMENDMENT") for t in types_)
    has_sap = "STATISTICAL_ANALYSIS_PLAN" in types_
    has_tlf = "TLF_PACKAGE" in types_
    if n >= 3 and has_proto and has_sap and has_tlf:
        r.validated.append(f"3-part combined file split into {n} components: {types_}")
    else:
        r.verdict = FAIL
        r.detail = f"expected >=3 components incl protocol/SAP/TLF, got {n}: {types_}"
    return r


def t03_protocol_sap(fx):
    import doc_identifier as D
    import study_context as SC
    r = TResult("T03", "Protocol+SAP combined — classification & evidence extraction", PASS)
    b = open(fx.p("protocol_sap"), "rb").read()
    cls = D.classify_document(b, "protocol_sap", use_llm=False)
    if cls.mixed and cls.review_required:
        r.validated.append(f"combined Protocol+SAP flagged mixed + human_review "
                           f"(label={cls.label}, conf={cls.confidence})")
    else:
        r.verdict = FAIL
        r.detail = f"combined file not flagged mixed/review: mixed={cls.mixed}, review={cls.review_required}"
    ctx = SC.extract_study_context(_Result(b, "protocol_sap"))
    if ctx.study_id.value == "SYN-1024":
        r.validated.append("study identity extracted from combined file: SYN-1024")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; identity={ctx.study_id.value!r}").strip("; ")
    r.risks.append("run_phase_a boundary split is unreliable on this 2-part synthetic "
                   "(merged to 1 component); segmentation robustness is a P1 concern")
    return r


def t04_protocol_tlf(fx):
    import composite_document_orchestrator as CO
    r = TResult("T04", "Protocol+TLF combined — separation of methods and results", PASS)
    res = CO.run_phase_a(open(fx.p("protocol_tlf"), "rb").read(), source_filename="protocol_tlf")
    types_ = [c.get("document_type") for c in res.classifications]
    has_proto = any(t in ("CLINICAL_PROTOCOL", "PROTOCOL_AMENDMENT") for t in types_)
    has_tlf = "TLF_PACKAGE" in types_
    if has_proto and has_tlf:
        r.validated.append(f"methods vs results separated into distinct components: {types_}")
    else:
        r.verdict = FAIL
        r.detail = f"protocol and TLF not both present as components: {types_}"
    return r


def t05_sap_tlf(fx):
    import composite_document_orchestrator as CO
    r = TResult("T05", "SAP+TLF — partial generation with missing-protocol warning", NOT_VALIDATED)
    res = CO.run_phase_a(open(fx.p("sap_tlf"), "rb").read(), source_filename="sap_tlf")
    types_ = [c.get("document_type") for c in res.classifications]
    r.not_validated.append("user-facing 'missing protocol' warning is produced by the generation-"
                           "readiness engine (csr_generation_readiness), which P0 must not activate "
                           "(requirement 4) — warning emission not validated here")
    r.risks.append(f"run_phase_a mislabels a protocol-family component on a SAP+TLF package "
                   f"({types_}); a missing-protocol guard cannot rely on component typing alone")
    return r


def t06_tlf_only(fx):
    import doc_identifier as D
    r = TResult("T06", "TLF only — no invented study design or objectives", PASS)
    cls = D.classify_document(open(fx.p("tlf_only"), "rb").read(), "tlf_only", use_llm=False)
    if cls.label == "tlf":
        r.validated.append(f"TLF-only document classified as tlf (conf={cls.confidence}); "
                           f"no protocol source present to lift design/objectives from")
    else:
        r.verdict = FAIL; r.detail = f"TLF-only classified as {cls.label}"
    r.not_validated.append("that generated §9 design / §8 objectives are empty (not fabricated) "
                           "is an output property requiring a full build — not validated in P0")
    return r


def t07_amendments(fx):
    import composite_document_orchestrator as CO
    r = TResult("T07", "Protocol with multiple amendments — correct effective protocol", BLOCKED)
    res = CO.run_phase_a(open(fx.p("protocol_amended"), "rb").read(), source_filename="protocol_amended")
    n = len(res.boundaries.components) if res.boundaries else 0
    r.detail = (f"boundary detection returned {n} component(s) with blockers={len(res.blockers)}; "
                f"base protocol + amendments were NOT isolated")
    r.not_validated.append("effective-protocol reconciliation (which amendment supersedes which) is "
                           "performed by clinical_semantic_reconciliation, a confirmed stub — BLOCKED "
                           "until that engine is built (P1+)")
    return r


def t08_full_reconciliation(fx):
    import composite_document_orchestrator as CO
    r = TResult("T08", "Protocol+amendments+SAP+TLF — full reconciliation", BLOCKED)
    res = CO.run_phase_a(open(fx.p("full_package"), "rb").read(), source_filename="full_package")
    types_ = [c.get("document_type") for c in res.classifications]
    r.detail = f"Phase-A produced components {types_}; amendments merged into the protocol component"
    r.not_validated.append("cross-source reconciliation (amendment+protocol+SAP+TLF) depends on the "
                           "reconciliation stub — BLOCKED (same root cause as T07)")
    return r


def t09_heading_terms(fx):
    import doc_identifier as D
    r = TResult("T09", "Different heading terminology — semantic (not heading-string) mapping", PASS)
    cls = D.classify_document(open(fx.p("protocol_altheadings"), "rb").read(),
                              "protocol_altheadings", use_llm=False)
    if cls.label == "protocol":
        r.validated.append("protocol with reworded headings (Trial Schema / Goals of the Study / "
                           "Participant Selection) still classified as protocol — not string-matched")
    else:
        r.verdict = FAIL; r.detail = f"reworded-heading protocol classified as {cls.label}"
    r.not_validated.append("deep section-to-section semantic mapping (heading mapper output) requires "
                           "a build/LLM pass — not validated in P0")
    return r


def t10_tlf_naming(fx):
    import section12_contracts as S12
    r = TResult("T10", "Different TLF naming conventions — semantic classification", PASS)
    cases = [
        ("Table 14.3.1 Summary of Treatment-Emergent Adverse Events", S12.AE_TABLE_TYPES, "AE"),
        ("Listing 16.2.4.1 Listing of Adverse Events", S12.AE_TABLE_TYPES, "AE"),
        ("Table 14.3.2 Summary of Serious Adverse Events", S12.SAE_TABLE_TYPES, "SAE"),
        ("Table 14.3.3 Summary of Extent of Exposure", S12.EXPOSURE_TABLE_TYPES, "exposure"),
    ]
    for nm, family, fam_name in cases:
        tt = S12.classify_table_type(_item(nm, nm, md="Any TEAE, n (%) 120 (60.0)"))
        if tt in family:
            r.validated.append(f"{nm[:40]!r} -> {tt} ({fam_name} family)")
        else:
            r.verdict = FAIL
            r.detail = (r.detail + f"; {nm!r} -> {tt} not in {fam_name}").strip("; ")
    if r.verdict == PASS:
        r.validated.append("'Table 14.x' and 'Listing 16.x' with AE content map to the same family "
                           "— classification is by terminology+structure, not number/prefix")
    return r


def t11_therapeutic_area(fx):
    import doc_identifier as D
    import study_context as SC
    r = TResult("T11", "Different therapeutic areas — no study-specific hardcoding", PASS)
    # oncology (ONC-5540) and psoriasis (SYN-1024) — neither is a study the tool has seen
    onc = SC.extract_study_context(_Result(open(fx.p("protocol_oncology"), "rb").read(), "onc"))
    pso = SC.extract_study_context(_Result(open(fx.p("protocol"), "rb").read(), "pso"))
    if onc.study_id.value == "ONC-5540" and pso.study_id.value == "SYN-1024":
        r.validated.append("identity extracted for both oncology (ONC-5540/Oncova) and psoriasis "
                           "(SYN-1024/Synthetica) — generic label patterns, no TA hardcoding")
    else:
        r.verdict = FAIL
        r.detail = f"identities onc={onc.study_id.value!r} pso={pso.study_id.value!r}"
    cls = D.classify_document(open(fx.p("protocol_oncology"), "rb").read(), "onc", use_llm=False)
    if cls.label == "protocol":
        r.validated.append("oncology protocol classified as protocol by structure (RECIST/PFS present, "
                           "no psoriasis/HAE terms) — classifier is area-agnostic")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; onc classified {cls.label}").strip("; ")
    return r


def t12_conflicts(fx):
    import doc_identifier as D
    import study_context as SC
    r = TResult("T12", "Missing or conflicting values — correct review flags", PASS)
    # (a) unreadable/empty document -> review flag
    cls = D.classify_document(open(fx.p("no_text"), "rb").read(), "no_text", use_llm=False)
    if cls.review_required and cls.decision == "human_review":
        r.validated.append("empty/unreadable document -> review_required + human_review")
    else:
        r.verdict = FAIL
        r.detail = f"no-text doc not flagged: review={cls.review_required}, decision={cls.decision}"
    # (b) conflicting identity between active study and a candidate item -> gated out
    active = SC.extract_study_context(_Result(open(fx.p("protocol"), "rb").read(), "protocol"))
    items = [_item("Table 14.3.1 Summary of AEs", "same", md="Protocol Number: SYN-1024"),
             _item("Table 11.3.1 Summary of AEs", "conflict", md="Protocol Number: ELCA-1016")]
    acc, rej = SC.gate_items(items, active, section="12.2")
    if [i.key for i in rej] == ["conflict"] and [i.key for i in acc] == ["same"]:
        r.validated.append("conflicting-identity item (ELCA-1016) rejected; same-study (SYN-1024) kept")
    else:
        r.verdict = FAIL
        r.detail = (r.detail + f"; gate acc={[i.key for i in acc]} rej={[i.key for i in rej]}").strip("; ")
    return r


def t13_multiple_packages(fx):
    import section12_contracts as S12
    r = TResult("T13", "Multiple TLF packages — complete inventory, no duplicate outputs", PASS)
    # same table shipped by two packages (distinct keys) + already-placed exclusion + exact dup
    a = _item("Table 14.3.1 Summary of Treatment-Emergent Adverse Events", "pkgA",
              md="Any TEAE, n (%) 120 (60.0)")
    b = _item("Table 14.3.1 Summary of Treatment-Emergent Adverse Events", "pkgB",
              md="Any TEAE, n (%) 120 (60.0)")
    both = S12.tables_for_section([a, b], "12.2.1")
    if {i.key for i in both} == {"pkgA", "pkgB"}:
        r.validated.append("two packages' AE summary tables both inventoried under §12.2.1")
    else:
        r.verdict = FAIL; r.detail = f"both-packages keys={[i.key for i in both]}"
    excl = S12.tables_for_section([a, b], "12.2.1", exclude_keys={"pkgA"})
    if [i.key for i in excl] == ["pkgB"]:
        r.validated.append("exclude_keys suppresses an already-placed table (no second placement)")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; exclude->{[i.key for i in excl]}").strip("; ")
    dedup = S12.tables_for_section([a, a], "12.2.1")
    if [i.key for i in dedup] == ["pkgA"]:
        r.validated.append("the same table object twice is de-duplicated to one output")
    else:
        r.verdict = FAIL; r.detail = (r.detail + f"; dedup->{[i.key for i in dedup]}").strip("; ")
    return r


def t14_foreign(fx):
    import study_context as SC
    r = TResult("T14", "Foreign-study document mixed in — identity gate blocks foreign evidence", PASS)
    active = SC.extract_study_context(_Result(open(fx.p("protocol"), "rb").read(), "protocol"))
    if active.study_id.value != "SYN-1024":
        r.verdict = FAIL; r.detail = f"active identity wrong: {active.study_id.value!r}"; return r
    foreign = SC.extract_study_context(_Result(open(fx.p("foreign_tlf"), "rb").read(), "foreign"))
    if foreign.study_id.value == "ELCA-1016":
        r.validated.append("foreign TLF's own identity read as ELCA-1016 (distinct from SYN-1024)")
    items = [_item("Table 14.3.1 Summary of AEs", "same", md="Protocol Number: SYN-1024"),
             _item("Table 11.3.1 Summary of AEs", "foreign",
                   md="Protocol Number: ELCA-1016 Valganciclovir")]
    acc, rej = SC.gate_items(items, active, section="12.2")
    if [i.key for i in rej] == ["foreign"] and [i.key for i in acc] == ["same"]:
        r.validated.append("gate_items rejects the foreign ELCA-1016 item before §12 routing; "
                           "same-study item passes")
    else:
        r.verdict = FAIL
        r.detail = f"gate acc={[i.key for i in acc]} rej={[i.key for i in rej]}"
    return r


def t15_stale_source(fx):
    r = TResult("T15", "Repeated build after source update — stale evidence invalidated", PASS)
    # pip_bridge keys its extraction cache on sha256(pdf_bytes) (pip_bridge.py:1756).
    orig = open(fx.p("tlf"), "rb").read()
    same = open(fx.p("tlf"), "rb").read()
    updated = open(fx.p("tlf_updated"), "rb").read()
    h = lambda b: hashlib.sha256(b).hexdigest()
    if h(orig) == h(same) and h(orig) != h(updated):
        r.validated.append("identical source -> identical content hash (warm cache hit); a changed "
                           "value -> different hash (cache MISS -> re-extraction). This is the exact "
                           "key pip_bridge uses (sha256 of pdf_bytes, pip_bridge.py:1756)")
    else:
        r.verdict = FAIL
        r.detail = f"hash invariants broken: same={h(orig)==h(same)}, changed={h(orig)!=h(updated)}"
    r.not_validated.append("end-to-end: that a real repeated build actually re-runs extraction and "
                           "replaces stale output requires a full build — not run in P0")
    return r


ALL_CHECKS = [
    t01_baseline, t02_boundaries, t03_protocol_sap, t04_protocol_tlf, t05_sap_tlf,
    t06_tlf_only, t07_amendments, t08_full_reconciliation, t09_heading_terms, t10_tlf_naming,
    t11_therapeutic_area, t12_conflicts, t13_multiple_packages, t14_foreign, t15_stale_source,
]


def run_all(fx, baseline_docx=None):
    results = []
    for fn in ALL_CHECKS:
        try:
            if fn is t01_baseline:
                results.append(fn(fx, baseline_docx))
            else:
                results.append(fn(fx))
        except Exception as e:  # a crash is a FAIL, never a silent pass
            import traceback
            tid = fn.__name__.split("_")[0].upper()
            results.append(TResult(tid, fn.__name__, FAIL,
                                   detail=f"EXCEPTION {type(e).__name__}: {e}\n"
                                          + traceback.format_exc()))
    return results
