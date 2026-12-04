"""Production-qualification runner (Phase-2 QA master prompt §31/§32).

Combines the three test layers into one honest qualification verdict. Crucially, a green Layer 1
(the 19 deterministic tests) does NOT by itself make the system PRODUCTION_QUALIFIED:

    LAYER 1  Deterministic / unit / synthetic      -> UNIT_TEST_PASS
    LAYER 2  Real-PDF integration (qa_fixtures/)    -> INTEGRATION_TEST_PASS / PENDING / FAIL
    LAYER 3  Unseen-study generalization           -> GENERALIZATION_PASS   / PENDING / FAIL

    PRODUCTION_QUALIFIED  ==  all required layers PASS

Run:
    python qa_qualify.py            # full (runs real-PDF layers if fixtures exist)
    python qa_qualify.py --unit     # Layer 1 only
"""

from __future__ import annotations

import sys

REQUIRED = ("UNIT_TEST_PASS", "INTEGRATION_TEST_PASS", "GENERALIZATION_PASS")


def _layer1() -> dict:
    import tests_regression as T
    res = T.run_all(verbose=False)
    status = "UNIT_TEST_PASS" if res["failed"] == 0 else "FAIL"
    return {"status": status, "passed": res["passed"], "failed": res["failed"],
            "total": res["total"]}


def _map(layer_status: str, pass_label: str) -> str:
    return {"PASS": pass_label, "FAIL": "FAIL", "PENDING": "PENDING",
            "ERROR": "FAIL"}.get(layer_status, "PENDING")


def qualify(*, run_real: bool = True, use_llm: bool = True) -> dict:
    report: dict = {"layers": {}}
    # Layer 1
    l1 = _layer1()
    report["layers"]["layer1_unit"] = l1

    # Layers 2 & 3 (real PDFs) — PENDING when no fixtures / when skipped
    if run_real:
        import qa_integration as I
        l2 = I.run_layer2(use_llm=use_llm)
        l3 = I.run_layer3(use_llm=use_llm)
    else:
        l2 = {"status": "PENDING", "reason": "real-PDF layer skipped (--unit)"}
        l3 = {"status": "PENDING", "reason": "real-PDF layer skipped (--unit)"}
    report["layers"]["layer2_integration"] = l2
    report["layers"]["layer3_generalization"] = l3

    states = {
        "UNIT_TEST": l1["status"] if l1["status"] == "UNIT_TEST_PASS" else "FAIL",
        "INTEGRATION_TEST": _map(l2["status"], "INTEGRATION_TEST_PASS"),
        "GENERALIZATION": _map(l3["status"], "GENERALIZATION_PASS"),
        # clinical QA is a human sign-off on Layer-2 truth; automatable only as "truth present + PASS"
        "CLINICAL_QA": ("CLINICAL_QA_PASS" if l2["status"] == "PASS" else "PENDING"),
    }
    qualified = (states["UNIT_TEST"] == "UNIT_TEST_PASS"
                 and states["INTEGRATION_TEST"] == "INTEGRATION_TEST_PASS"
                 and states["GENERALIZATION"] == "GENERALIZATION_PASS"
                 and states["CLINICAL_QA"] == "CLINICAL_QA_PASS")
    report["states"] = states
    report["overall"] = "PRODUCTION_QUALIFIED" if qualified else "NOT_QUALIFIED"
    return report


# ------------------------------------------------------------------ final matrix (#32)
_MATRIX_ROWS = [
    ("Existing 19 deterministic tests", lambda r: r["layers"]["layer1_unit"]["status"] == "UNIT_TEST_PASS"),
    ("Real Protocol/SAP/TLF extraction", "layer2"),
    ("§10 / §11 / §12 real-document validation", "layer2"),
    ("Table extraction", "layer2"),
    ("Figure extraction", "layer2"),
    ("Study identity", "layer2"),
    ("Cross-study isolation", "layer2"),
    ("Numeric / population / cross-section reconciliation", "layer2"),
    ("Figure narratives", "layer2"),
    ("Claim traceability", "layer2"),
    ("OCR robustness", "manual"),
    ("Multi-page tables", "layer2"),
    ("Multi-panel figures", "layer2"),
    ("Unseen study", "layer3"),
]


def _cell(report, kind):
    if callable(kind):
        return "PASS" if kind(report) else "FAIL"
    if kind == "layer2":
        return report["layers"]["layer2_integration"]["status"]
    if kind == "layer3":
        return report["layers"]["layer3_generalization"]["status"]
    if kind == "manual":
        return "PENDING"      # requires QA-provided scanned fixtures + human sign-off
    return "PENDING"


def print_matrix(report: dict) -> None:
    print("\n=== CSR §10/11/12 QUALIFICATION MATRIX ===\n")
    w = max(len(r[0]) for r in _MATRIX_ROWS) + 2
    for label, kind in _MATRIX_ROWS:
        print(f"  {label.ljust(w)} {_cell(report, kind)}")
    print(f"\n  {'Overall production qualification'.ljust(w)} {report['overall']}")
    print("\nStates:")
    for k, v in report["states"].items():
        print(f"  {k:18} {v}")
    l1 = report["layers"]["layer1_unit"]
    print(f"\nLayer 1: {l1['passed']}/{l1['total']} deterministic tests passed.")
    for lname, key in (("Layer 2 (real-PDF integration)", "layer2_integration"),
                       ("Layer 3 (unseen study)", "layer3_generalization")):
        L = report["layers"][key]
        extra = f" — {L.get('reason')}" if L.get("reason") else \
            f" — {len(L.get('studies', []))} study fixture(s)"
        print(f"{lname}: {L['status']}{extra}")
    if report["overall"] != "PRODUCTION_QUALIFIED":
        print("\nNOT production-qualified: real-document and unseen-study layers must PASS "
              "(add QA fixtures under qa_fixtures/ — see qa_fixtures/README.md).")


def main() -> int:
    run_real = "--unit" not in sys.argv
    rep = qualify(run_real=run_real)
    print_matrix(rep)
    return 0 if rep["overall"] == "PRODUCTION_QUALIFIED" else 2


if __name__ == "__main__":
    sys.exit(main())
