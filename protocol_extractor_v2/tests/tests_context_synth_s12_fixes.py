"""Regression tests for the Dec-16 §12 context-synthesis fixes (csr_context_synth):

1. Transition sentence de-duplication — the "No validated TLF table…" sentence must appear EXACTLY
   ONCE as the final sentence, even when the model wove a paraphrase (dropped auxiliary verb) into
   the body and then appended the exact sentence.
2. Stray standalone "Not applicable." sentence must be scrubbed (but a legitimate in-clause
   "not applicable to…" must survive).
3. Estimand / intercurrent-event (ICE) efficacy language must be dropped from §12 passages so it
   cannot populate §12.7 Concomitant Medication via the shared "rescue medication" keyword — while
   a genuine concomitant-medication sentence survives.
4. §12.2.x adverse-event anchor — efficacy-subgroup / administrative sentences are dropped, AE
   sentences kept.
"""
import csr_context_synth as CCS

_TLF = "No validated TLF table was identified for this analysis in the supplied package."


def _count_tlf(s: str) -> int:
    return s.lower().count("no validated tlf table")


def test_dedupe_exact_double():
    s = ("The protocol planned X, and no validated TLF table was identified for this analysis in "
         "the supplied package. " + _TLF)
    out = CCS._dedupe_transition(s, _TLF)
    assert _count_tlf(out) == 1
    assert out.rstrip().endswith(_TLF)


def test_dedupe_paraphrase_plus_exact():
    # model paraphrase drops the auxiliary "was" in the woven clause
    s = ("The SAP planned analysis without endpoints, with no validated TLF table identified for "
         "this analysis in the supplied package. " + _TLF)
    out = CCS._dedupe_transition(s, _TLF)
    assert _count_tlf(out) == 1
    assert out.rstrip().endswith(_TLF)


def test_dedupe_adds_when_missing():
    out = CCS._dedupe_transition("The protocol planned Z with no extra detail", _TLF)
    assert _count_tlf(out) == 1
    assert out.rstrip().endswith(_TLF)


def test_scrub_standalone_not_applicable():
    s = "No events were identified up to cutoff. Not applicable. Something else followed."
    out = CCS._scrub_context_meta(s)
    assert "Not applicable." not in out
    assert "No events were identified" in out and "Something else followed." in out


def test_scrub_keeps_inclause_not_applicable():
    s = "The criterion was not applicable to this cohort and no issue arose."
    out = CCS._scrub_context_meta(s)
    assert "not applicable to this cohort" in out.lower()


def test_estimand_ice_dropped_concomitant_kept():
    passages = [
        {"evidence": "The intercurrent event (ICE) was the intake of rescue medication; the "
                     "time-to-event variable was right-censored at time zero."},
        {"evidence": "The treatment policy strategy did not classify rescue medication use as "
                     "treatment failure."},
        {"evidence": "Rescue medication permitted was C1-inhibitor; prohibited concomitant "
                     "prophylaxis included lanadelumab."},
    ]
    kept = [p["evidence"] for p in CCS._drop_efficacy_prose(passages)]
    assert len(kept) == 1
    assert "C1-inhibitor" in kept[0]


def test_ae_anchor_drops_efficacy_and_admin():
    passages = [
        {"evidence": "Individual efficacy results were provided in supplemental listings for reference."},
        {"evidence": "The clinical study protocol was approved by the sponsor."},
        {"evidence": "Treatment-emergent adverse events were listed per participant with SOC and "
                     "preferred term."},
    ]
    kept = [p["evidence"] for p in CCS._require_ae_anchor(passages)]
    assert len(kept) == 1
    assert "Treatment-emergent adverse events" in kept[0]
