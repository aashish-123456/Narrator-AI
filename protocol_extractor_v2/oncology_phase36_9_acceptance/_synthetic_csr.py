"""Render one synthetic CSR. Does not read the ELCA-1016 protocol."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["CSR_ENFORCE_STUDY_PACKAGE"] = "1"
os.environ.pop("OLLAMA_API_KEY", None)

import csr_export
import csr_package_readiness as readiness
import study_package_gate as gate
import tests_regression as regression

OUT = Path(__file__).resolve().parent / "synthetic_csr"
OUT.mkdir(parents=True, exist_ok=True)
STUDY = "SYN-P369-8801"
PROTO = (
    f"SYNTHETIC FIXTURE — not a clinical study\nProtocol Number: {STUDY}\n"
    "Sponsor: Synthetic Sponsor\nInvestigational Product: Synthetic Device\n"
    "Indication: Synthetic Condition\nA study of the synthetic device. Endpoint: synthetic response."
)
SAP = f"Statistical Analysis Plan\nProtocol Number: {STUDY}\nAnalysis of the synthetic endpoint in the ITT population."
TLF = f"Table 14.1 Synthetic counts\nStudy {STUDY}\nArm A 1/10 (10.0%). SYNTHETIC FIXTURE."
docs = [
    regression._doc("protocol", "synthetic_protocol.pdf", PROTO),
    regression._doc("sap", "synthetic_sap.pdf", SAP),
    regression._doc("tlf", "synthetic_tlf.pdf", TLF),
]
assessment = gate.assess_package(docs, required_types=("sap", "tlf"))
report = readiness.dependency_report(assessment)
if not report["can_generate"]:
    raise SystemExit(f"package not ready: {report}")
before = Path(csr_export.DEFAULT_TEMPLATE).read_bytes()
objectives = readiness.supported_objectives(docs, assessment)
if objectives is None or STUDY not in objectives.markdown:
    raise SystemExit("supported draft did not quote the synthetic protocol")
result = csr_export.fill_template(
    csr_export.DEFAULT_TEMPLATE, None, [], "SYN-P369-8801_supported_draft", str(OUT),
    package_docs=docs, objectives=objectives,
)
after = Path(csr_export.DEFAULT_TEMPLATE).read_bytes()
payload = {
    "study_id": STUDY,
    "label": "SYNTHETIC FIXTURE — not a clinical study",
    "package": report,
    "export": {key: str(value) if not isinstance(value, (list, dict)) else value for key, value in result.items() if key != "package_warning"},
    "template_unchanged": before == after,
    "accepted_for_population": False,
}
(OUT / "generation.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
print(json.dumps({"docx": result.get("docx"), "pdf": result.get("pdf"), "template_unchanged": before == after}))
