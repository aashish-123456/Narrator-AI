"""Live production-path build. Does not set POPULATED. Disposable runner."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "csr_tool"))

from csr_rulebook_build import (
    ORIGINAL_TEMPLATE,
    ORIGINAL_TEMPLATE_HASH,
    build_rulebook_csr,
    file_sha256,
)

PROTO = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology Study protocol..pdf")
TLF = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf")
OUT = Path(__file__).resolve().parent / "studies" / "MED1-202201" / "production_path"


def main() -> None:
    if not PROTO.is_file() or not TLF.is_file():
        raise SystemExit("Oncology protocol/tables PDFs are not on disk.")
    res = build_rulebook_csr(
        protocol_bytes=PROTO.read_bytes(),
        protocol_name=PROTO.name,
        tlf_docs=[{"bytes": TLF.read_bytes(), "name": TLF.name}],
        out_dir=OUT,
        name="MED1-202201_CSR",
        metadata={},
    )
    after = file_sha256(ORIGINAL_TEMPLATE) if ORIGINAL_TEMPLATE.is_file() else ""
    keys = (
        "docx", "pdf", "study_id", "engine", "used_worked_example",
        "protocol_blocks", "sap_blocks", "tlf_blocks", "tlf_structured_count",
        "automatic_qc_approval", "qc_status", "populated", "accepted_for_population",
        "template_unchanged", "local_llm", "production",
    )
    payload = {k: res.get(k) for k in keys}
    payload["qc_summary"] = (res.get("qc") or {}).get("summary")
    payload["template_hash_after"] = after
    payload["template_hash_ok"] = after == ORIGINAL_TEMPLATE_HASH
    print(json.dumps(payload, indent=2, default=str))
    if res.get("populated") or res.get("accepted_for_population"):
        raise SystemExit("POPULATED was set; that is not allowed.")
    if after != ORIGINAL_TEMPLATE_HASH:
        raise SystemExit("Original template hash changed.")


if __name__ == "__main__":
    main()
