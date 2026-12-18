import json
import shutil
import subprocess
from pathlib import Path

import csr_page_extraction as ocr
import csr_production_security as security

ROOT = Path(__file__).resolve().parents[1]
library = ocr.read_library(
    ROOT / "oncology_phase36_6_acceptance" / "pipeline_library" / "pip.sqlite",
    "coronary artery disease.pdf",
)
transcript_path = ROOT / "oncology_phase36_9_acceptance" / "page3_ocr" / "page3.txt"
transcript = transcript_path.read_text(encoding="utf-8")
binary = shutil.which("tesseract") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"
version = subprocess.run([binary, "--version"], capture_output=True, text=True, check=False)
record = ocr.record_ocr_page(
    source_sha256=library["file_hash"],
    document_id=library["document_id"],
    page_number=3,
    transcript=transcript,
    engine="tesseract",
    engine_version=(version.stdout or version.stderr).splitlines()[0] if (version.stdout or version.stderr) else "",
    method="image_to_string",
    native_chars=0,
)
view = ocr.posture(library, [record])
out = Path(__file__).resolve().parent
out.mkdir(parents=True, exist_ok=True)
stored = {
    "record": record,
    "document_state": view["document_state"],
    "library_status": view["library_status"],
    "pipeline_coverage_pct": view["pipeline_coverage_pct"],
    "coverage": view["coverage"],
    "pending_regions": view["pending_regions"],
    "page3": next(page for page in view["pages"] if page["page_number"] == 3),
    "page_outcomes": {},
    "oidc": {
        "production_ready": security.assess().get("production_ready"),
        "reason": security.assess().get("reason"),
    },
    "library_row_changed": False,
    "populated": False,
}
counts = {}
for page in view["pages"]:
    counts[page["outcome"]] = counts.get(page["outcome"], 0) + 1
stored["page_outcomes"] = counts
(out / "elca_page3_ocr.json").write_text(json.dumps(stored, indent=2), encoding="utf-8")
print(json.dumps({
    "state": stored["document_state"],
    "coverage": stored["coverage"]["coverage_pct"],
    "recorded": stored["coverage"]["recorded_transcript_pct"],
    "outcomes": counts,
    "page3": stored["page3"]["outcome"],
    "chars": record["text_length"],
    "oidc": stored["oidc"]["reason"],
}))
