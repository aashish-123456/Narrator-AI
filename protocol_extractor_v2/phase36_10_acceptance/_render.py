"""Render the synthetic package twice through the existing Word path."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["CSR_ENFORCE_STUDY_PACKAGE"] = "1"
os.environ.pop("OLLAMA_API_KEY", None)

import csr_export
import csr_section_package as package
import study_package_gate as gate
import tests_regression as regression

OUT = Path(__file__).resolve().parent / "synthetic_csr"
OUT.mkdir(parents=True, exist_ok=True)
STUDY = package.STUDY_ID
PROTOCOL = (
    "SYNTHETIC FIXTURE — not a clinical study\n"
    f"Protocol Number: {STUDY}\n"
    f"{package.STATEMENT}\n"
    "Mean age was 64 years.\n"
    "Mean age was 70 years.\n"
)
SAP = f"Statistical Analysis Plan\nProtocol Number: {STUDY}\nAnalysis of the synthetic endpoint.\n"
TLF = f"Table 14.1 Synthetic counts\nStudy {STUDY}\nArm A {package.TABLE_VALUE}. SYNTHETIC FIXTURE.\n"
DOCS = [
    regression._doc("protocol", "synthetic_protocol.pdf", PROTOCOL),
    regression._doc("sap", "synthetic_sap.pdf", SAP),
    regression._doc("tlf", "synthetic_tlf.pdf", TLF),
]
FOREIGN = {
    "evidence_id": "EV-FOREIGN",
    "study_id": package.FOREIGN_STUDY,
    "heading_numbers": ["8"],
    "full_text": f"Protocol Number: {package.FOREIGN_STUDY}",
    "document_name": "foreign_sap.pdf",
    "page_number": 1,
    "extraction_status": "PARSED",
}


def main() -> None:
    built = package.build_section_package(DOCS, foreign_rows=[FOREIGN])
    inputs = package.render_inputs(built)
    assessment = gate.assess_package(DOCS, required_types=("sap", "tlf"))
    if not assessment.can_generate()[0]:
        raise SystemExit("synthetic package was not generable")
    template = Path(csr_export.DEFAULT_TEMPLATE)
    before = template.read_bytes()
    renders = []
    for name in ("SYN-P3610_a", "SYN-P3610_b"):
        result = csr_export.fill_template(
            str(template), None, inputs["tlf_items"], name, str(OUT),
            package_docs=DOCS, objectives=inputs["objectives"],
            section_bundles=inputs["section_bundles"],
        )
        renders.append({"name": name, "docx": result.get("docx"), "pdf": result.get("pdf"),
                        "placed": result.get("placed"), "missing": result.get("missing")})
    after = template.read_bytes()
    import fitz
    inspections = []
    for item in renders:
        document = fitz.open(item["pdf"])
        text = "\n".join(page.get_text("text") for page in document)
        document.close()
        inspections.append({
            "pdf": item["pdf"],
            "pages": None,
            "study_id": text.find(STUDY),
            "statement": text.find(package.STATEMENT),
            "table_value": text.count(package.TABLE_VALUE),
            "draft": text.find("Draft, not approved."),
            "foreign": text.find(package.FOREIGN_STUDY),
            "elca": text.find("ELCA-1016"),
            "conflict_age": text.find("Mean age"),
            "html": text.find("<p "),
        })
    payload = {
        "study_id": STUDY,
        "statement": package.STATEMENT,
        "table_value": package.TABLE_VALUE,
        "content_version": built["content_version"],
        "decision": package.decide(built),
        "foreign_excluded": built["foreign_excluded"],
        "sections": [
            {"heading": row["heading_number"], "stage": row["coverage_stage"], "evidence_ids": row["evidence_ids"]}
            for row in built["sections"]
        ],
        "renders": renders,
        "inspections": inspections,
        "template_unchanged": before == after,
        "template_sha256": hashlib.sha256(after).hexdigest(),
        "accepted_for_population": False,
        "populated": False,
    }
    (OUT / "generation.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"inspections": inspections, "template_unchanged": before == after}))


if __name__ == "__main__":
    main()
