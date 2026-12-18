"""P0 acceptance harness runner.

Usage (faithful interpreter; from protocol_extractor_v2):
    PYTHONPATH="<venv>/Lib/site-packages;." python -m csr_acceptance_harness.run_harness

Steps:
  1. Build synthetic T01-T15 fixtures into a work dir.
  2. Capture the RAPIDe-3 legacy baseline docx digests (binary + structural) to baseline/.
  3. Exercise the CSR_PIPELINE feature-flag contract.
  4. Run the T01-T15 checks and print PASS / FAIL / BLOCKED / NOT_VALIDATED separately.

Read-only w.r.t. production code: it imports and calls modules; it writes only
inside this package's own baseline/ and a scratch fixtures dir.
"""

from __future__ import annotations

import json
import os
import sys

import csr_pipeline_config as CFG
from csr_acceptance_harness import docx_compare
from csr_acceptance_harness.fixture_builder import build_fixtures
from csr_acceptance_harness import test_t01_t15 as T

_HERE = os.path.dirname(os.path.abspath(__file__))
_BASELINE_DIR = os.path.join(_HERE, "baseline")

# Candidate legacy reference outputs, best first.
_BASELINE_CANDIDATES = [
    os.path.join("csr_tool", "Deucrictibant_reference_build.docx"),
    os.path.join("csr_tool", "Deucrictibant_openrouter_e2e.docx"),
]


def _find_baseline():
    for rel in _BASELINE_CANDIDATES:
        if os.path.exists(rel):
            return os.path.abspath(rel)
    return None


def capture_baseline(docx_path):
    os.makedirs(_BASELINE_DIR, exist_ok=True)
    rec = {
        "source": docx_path,
        "size_bytes": os.path.getsize(docx_path),
        "binary_sha256": docx_compare.binary_sha256(docx_path),
        "structural": docx_compare.structural_digest(docx_path).to_dict(),
    }
    with open(os.path.join(_BASELINE_DIR, "baseline_manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=2)
    return rec


def check_flag_behavior():
    """Validate the CSR_PIPELINE contract — legacy is the unconditional default."""
    rows = []
    cases = [
        ({}, CFG.LEGACY, "unset"),
        ({"CSR_PIPELINE": ""}, CFG.LEGACY, "empty"),
        ({"CSR_PIPELINE": "   "}, CFG.LEGACY, "whitespace"),
        ({"CSR_PIPELINE": "garbage"}, CFG.LEGACY, "unrecognised"),
        ({"CSR_PIPELINE": "legacy"}, CFG.LEGACY, "explicit legacy"),
        ({"CSR_PIPELINE": "LEGACY"}, CFG.LEGACY, "case-insensitive"),
        ({"CSR_PIPELINE": "composite"}, CFG.COMPOSITE, "composite"),
        ({"CSR_PIPELINE": " Compare "}, CFG.COMPARE, "compare w/ spaces"),
    ]
    ok = True
    for env, expected, label in cases:
        got = CFG.pipeline_mode(env)
        passed = (got == expected)
        ok = ok and passed
        rows.append((label, env.get("CSR_PIPELINE", "<unset>"), got, expected, passed))
    return ok, rows


def main():
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    work = os.environ.get("HARNESS_FIXTURE_DIR") or os.path.join(_HERE, "_fixtures_work")
    print("=" * 78)
    print("CSR ACCEPTANCE HARNESS (P0)")
    print("=" * 78)

    print("\n[1] Building synthetic fixtures ->", work)
    fx = build_fixtures(work)
    for k in sorted(fx.paths):
        print(f"    {k:22s} {os.path.getsize(fx.p(k)):7d} bytes")

    print("\n[2] Capturing legacy baseline")
    baseline = _find_baseline()
    if baseline:
        rec = capture_baseline(baseline)
        print(f"    baseline: {baseline}")
        print(f"    size={rec['size_bytes']} binary_sha256={rec['binary_sha256'][:16]}...")
        print(f"    structural combined={rec['structural']['combined'][:16]}... "
              f"text_len={rec['structural']['text_len']}")
    else:
        print("    WARNING: no baseline docx found; T01 will be NOT_VALIDATED")

    print("\n[3] Feature-flag contract (CSR_PIPELINE)")
    flag_ok, rows = check_flag_behavior()
    for label, raw, got, exp, passed in rows:
        print(f"    [{'ok' if passed else 'XX'}] {label:22s} {raw!r:14s} -> {got:9s} (expect {exp})")
    print(f"    flag contract: {'PASS' if flag_ok else 'FAIL'}")

    print("\n[4] Running T01-T15 checks\n")
    results = T.run_all(fx, baseline)

    buckets = {T.PASS: [], T.FAIL: [], T.BLOCKED: [], T.NOT_VALIDATED: []}
    for r in results:
        buckets.setdefault(r.verdict, []).append(r)
        print(f"  {r.tid}  [{r.verdict:13s}] {r.title}")
        for v in r.validated:
            print(f"        + {v}")
        for nv in r.not_validated:
            print(f"        ~ (not validated) {nv}")
        for rk in r.risks:
            print(f"        ! (risk) {rk}")
        if r.detail:
            print(f"        detail: {r.detail.splitlines()[0]}")
        print()

    print("=" * 78)
    print("SUMMARY (each category reported separately — requirement 8)")
    print("=" * 78)
    for cat in (T.PASS, T.FAIL, T.BLOCKED, T.NOT_VALIDATED):
        ids = ", ".join(r.tid for r in buckets.get(cat, []))
        print(f"  {cat:14s} {len(buckets.get(cat, [])):2d}  {ids}")
    print(f"  FLAG CONTRACT  {'PASS' if flag_ok else 'FAIL'}")

    # machine-readable artifact
    out = {
        "flag_contract_pass": flag_ok,
        "baseline": baseline,
        "results": [
            {"tid": r.tid, "title": r.title, "verdict": r.verdict,
             "validated": r.validated, "not_validated": r.not_validated,
             "risks": r.risks, "detail": r.detail}
            for r in results
        ],
    }
    with open(os.path.join(_HERE, "last_run.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print(f"\n  wrote {os.path.join(_HERE, 'last_run.json')}")

    # exit non-zero only on a genuine FAIL (BLOCKED / NOT_VALIDATED are expected in P0)
    hard_fail = bool(buckets.get(T.FAIL)) or not flag_ok
    return 1 if hard_fail else 0


if __name__ == "__main__":
    sys.exit(main())
