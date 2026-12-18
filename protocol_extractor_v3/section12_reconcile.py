"""Deterministic §12 numeric + cross-subsection reconciliation (master-prompt #32/#34/#47).

Consumes the Phase-3 structured result (section12_extractor.extract_section12) — it never sends
anything to an LLM and never silently corrects the source. Two checks the existing per-table
`_numeric_validation` does NOT do:

  * n/N/% ARITHMETIC (#32): for every arm with n, denominator and a reported percentage, verify
    the reported % matches n/denominator·100 within a rounding tolerance. A mismatch is a
    NUMERIC_CONFLICT (the original value is retained; nothing is overwritten).
  * CROSS-SUBSECTION death consistency (#34): if two §12 subsections each report an explicit total
    death count and they disagree, that is a GLOBAL_SAFETY_CONFLICT for human review.

Study-independent and source-grounded: only numbers already extracted from validated TLF grids are
compared. Returns a plain dict for the export + a UI panel; a conflict sets overall status FAIL so
the §12 quality gate cannot auto-finalise (#47).
"""

from __future__ import annotations

import re

_DEATH_CONCEPT = re.compile(r"\bdeaths?\b|\bdied\b|\bfatal|mortalit|deceased", re.I)
# a finding that is an explicit TOTAL death count (not a per-cause / per-SOC breakdown row)
_TOTAL_DEATH = re.compile(r"^\s*(total\s+)?(number\s+of\s+)?deaths?\b|all[- ]cause\s+death|"
                          r"\bdeaths?\s+\(", re.I)


def _arms(finding: dict):
    v = finding.get("value")
    if isinstance(v, dict):
        return (v.get("arms") or {})
    return {}


def reconcile(section12_result: dict, *, tol: float = 1.0) -> dict:
    """Run the numeric + cross-subsection checks over a Phase-3 Section12Result. `tol` is the
    allowed absolute difference (percentage points) between the reported and the recomputed %."""
    subs = (section12_result or {}).get("subsections", {}) or {}
    numeric_conflicts: list = []
    checked = 0
    # per-section explicit total-death counts, for the cross-subsection check
    death_by_section: dict = {}

    for section, d in subs.items():
        for f in (d.get("results") or []):
            concept = str(f.get("concept", "") or "")
            table_id = (f.get("source", {}) or {}).get("table_id", "")
            for arm_name, arm in _arms(f).items():
                n = arm.get("n")
                pct = arm.get("percentage")
                dd = arm.get("denominator")
                # impossible-count guard: a subject/event count can never exceed its own
                # denominator (an unambiguous data/population error — no false positives).
                if n is not None and dd not in (None, 0) and n > dd:
                    numeric_conflicts.append({
                        "section": section, "concept": concept[:60], "arm": str(arm_name)[:40],
                        "n": n, "denominator": dd, "reported_pct": pct, "table": table_id,
                        "reason": "IMPOSSIBLE_COUNT",
                        "detail": f"n={n} exceeds the denominator N={dd} for this arm"})
                # n/N/% arithmetic reconciliation
                if n is not None and pct is not None and dd not in (None, 0):
                    checked += 1
                    expected = n / dd * 100.0
                    if abs(expected - pct) > tol:
                        numeric_conflicts.append({
                            "section": section, "concept": concept[:60], "arm": str(arm_name)[:40],
                            "n": n, "denominator": dd, "reported_pct": pct,
                            "expected_pct": round(expected, 2), "table": table_id,
                            "reason": "NUMERIC_CONFLICT",
                            "detail": f"{n}/{dd} = {round(expected, 1)}% but the table "
                                      f"reports {pct}%"})
                # collect an explicit TOTAL death count for the cross-subsection check
                if n is not None and _TOTAL_DEATH.search(concept):
                    death_by_section.setdefault(section, set()).add(int(n))

    # ---- cross-section POPULATION reconciliation (#30): the analysis/safety-population size for a
    # given arm should be consistent across the §12 safety subsections (12.1 exposure ↔ 12.2 AE ↔
    # 12.3 SAE ↔ 12.4 deaths). Each aggregate row's denominator IS that arm's population, so per
    # subsection we take the MODAL denominator per arm (this absorbs legitimate subgroup rows) and
    # compare those population sizes across subsections. A disagreement is a population conflict.
    from collections import Counter
    pop_by_section: dict = {}          # {section: {arm: Counter(denominators)}}
    for section, d in subs.items():
        for f in (d.get("results") or []):
            for arm_name, arm in _arms(f).items():
                dd = arm.get("denominator")
                if dd in (None, 0):
                    continue
                pop_by_section.setdefault(section, {}).setdefault(str(arm_name), Counter())[int(dd)] += 1
    section_pop: dict = {}             # {section: {arm: modal population N}}
    for section, arms in pop_by_section.items():
        section_pop[section] = {a: c.most_common(1)[0][0] for a, c in arms.items() if c}
    population_conflicts: list = []
    all_arms = {a for arms in section_pop.values() for a in arms}
    psecs = sorted(section_pop)
    for arm in sorted(all_arms):
        for i in range(len(psecs)):
            for j in range(i + 1, len(psecs)):
                a, b = psecs[i], psecs[j]
                na, nb = section_pop[a].get(arm), section_pop[b].get(arm)
                if na is not None and nb is not None and na != nb:
                    population_conflicts.append({
                        "reason": "POPULATION_CONFLICT", "arm": arm, "sections": [a, b],
                        "detail": f"arm '{arm}' population is N={na} in §{a} but N={nb} in §{b}"})

    # cross-subsection death consistency: two sections each stating ONE explicit total, disagreeing
    cross_conflicts: list = []
    singles = {s: next(iter(v)) for s, v in death_by_section.items() if len(v) == 1}
    secs = sorted(singles)
    for i in range(len(secs)):
        for j in range(i + 1, len(secs)):
            a, b = secs[i], secs[j]
            if singles[a] != singles[b]:
                cross_conflicts.append({
                    "reason": "GLOBAL_SAFETY_CONFLICT", "concept": "total deaths",
                    "detail": f"§{a} reports {singles[a]} death(s) but §{b} reports "
                              f"{singles[b]} death(s)", "sections": [a, b]})

    status = "FAIL" if (numeric_conflicts or cross_conflicts or population_conflicts) else "PASS"
    return {
        "status": status,
        "arms_checked": checked,
        "numeric_conflicts": numeric_conflicts,
        "cross_conflicts": cross_conflicts,
        "population_conflicts": population_conflicts,
        "section_population": section_pop,
        "death_counts_by_section": {s: sorted(v) for s, v in death_by_section.items()},
        "summary": (f"{len(numeric_conflicts)} numeric conflict(s), "
                    f"{len(cross_conflicts)} cross-subsection conflict(s), "
                    f"{len(population_conflicts)} population conflict(s) "
                    f"across {checked} reconciled arm(s)"),
    }
