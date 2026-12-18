"""P1 registry-promotion verifier.

Usage (faithful interpreter; from protocol_extractor_v2):
    PYTHONPATH="<venv>/Lib/site-packages;." python -m csr_acceptance_harness.run_p1

Runs the P1 overlay invariants and prints the four-way summary. The full
end-to-end ON path (real pip extraction + Word build) is out of P1 scope and is
reported as NOT_VALIDATED, never PASS.
"""

from __future__ import annotations

import json
import os
import sys

from csr_acceptance_harness import test_p1_registry as P


def main():
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    print("=" * 78)
    print("CSR REGISTRY-PROMOTION VERIFIER (P1 — Option 1 overlay)")
    print("=" * 78)
    results = P.run_all()
    buckets = {}
    for r in results:
        buckets.setdefault(r.verdict, []).append(r)
        print(f"\n  {r.tid}  [{r.verdict}] {r.title}")
        for v in r.validated:
            print(f"        + {v}")
        for nv in r.not_validated:
            print(f"        ~ (not validated) {nv}")
        if r.detail:
            print(f"        detail: {r.detail.splitlines()[0]}")

    print("\n" + "=" * 78)
    print("SUMMARY")
    print("=" * 78)
    for cat in ("PASS", "FAIL", "BLOCKED", "NOT_VALIDATED"):
        ids = ", ".join(r.tid for r in buckets.get(cat, []))
        print(f"  {cat:14s} {len(buckets.get(cat, [])):2d}  {ids}")

    with open(os.path.join(os.path.dirname(__file__), "last_run_p1.json"), "w", encoding="utf-8") as fh:
        json.dump([{"tid": r.tid, "verdict": r.verdict, "title": r.title,
                    "validated": r.validated, "not_validated": r.not_validated,
                    "detail": r.detail} for r in results], fh, indent=2)
    return 1 if buckets.get("FAIL") else 0


if __name__ == "__main__":
    sys.exit(main())
