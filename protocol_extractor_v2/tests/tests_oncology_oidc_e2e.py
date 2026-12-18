"""Oncology rulebook build with OIDC readiness report. Does not set POPULATED."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "csr_tool"))

PROTO = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology Study protocol..pdf")
TLF = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf")
OUT = ROOT / "oncology_oidc_e2e"


def test_oidc_readiness_report():
    import csr_evidence_coverage as coverage
    import csr_phase15_reviewer_authorization as phase15

    ready = coverage.oidc_readiness()
    auth = phase15.auth_configuration_status()
    assert ready["accepted_for_population"] is False
    assert ready["typed_name_accepted"] is False
    print("OIDC operational:", auth["operational"])
    print("OIDC production_ready:", ready["production_ready"])
    print("OIDC end_to_end:", ready["end_to_end_oidc"])
    if not auth["operational"]:
        print("BLOCKER:", auth.get("blocker"))
    return ready, auth


def test_oncology_rulebook_build():
    from csr_rulebook_build import build_rulebook_csr, production_status

    if not PROTO.is_file() or not TLF.is_file():
        raise FileNotFoundError("Oncology protocol/tables PDFs missing")
    OUT.mkdir(parents=True, exist_ok=True)
    res = build_rulebook_csr(
        protocol_bytes=PROTO.read_bytes(),
        protocol_name=PROTO.name,
        tlf_docs=[{"bytes": TLF.read_bytes(), "name": TLF.name}],
        out_dir=OUT,
        name="MED1-202201_CSR",
        metadata={},
    )
    prod = production_status(res.get("local_llm"))
    assert res["populated"] is False
    assert res["accepted_for_population"] is False
    assert res["study_id"] == "MED1-202201"
    assert res["protocol_blocks"] == 103
    assert res["tlf_blocks"] == 14
    assert prod["populated"] is False
    summary = {
        "docx": res.get("docx"),
        "qc_status": res.get("qc_status"),
        "automatic_qc_approval": res.get("automatic_qc_approval"),
        "oidc": prod.get("oidc"),
        "production_ready": prod.get("production_ready"),
        "populated": res.get("populated"),
    }
    (OUT / "e2e_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return res


def _main():
    failed = 0
    for fn in (test_oidc_readiness_report, test_oncology_rulebook_build):
        try:
            fn()
            print(f"PASS {fn.__name__}")
        except Exception as exc:
            failed += 1
            print(f"FAIL {fn.__name__}: {type(exc).__name__}: {exc}")
    if failed:
        raise SystemExit(1)
    print("OK oncology OIDC e2e")


if __name__ == "__main__":
    _main()
